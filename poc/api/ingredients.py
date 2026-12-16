"""P2: find each medicine's active ingredients in RxNorm and flag shared ingredients.

No model is involved. Every flag comes from an RxNorm ingredient record, which is linked
as its source. A name RxNorm doesn't know is reported as not checked, never guessed.

Two ways to look a name up:
  - Online (default): NLM's public services, RxNav and then RxTerms.
  - Local first (MEDSCHECK_LOCAL_RXNORM=1): our own copy of RxNorm (rxnorm_db.py, D22). Only a
    name it doesn't have, or that could mean two different ingredients, goes online.

Privacy: a name that goes online is sent on its own, never with the rest of the list. Nothing
is stored, cached or logged here, and errors never carry medicine names.
"""

import json
import logging
import os
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

import rxnorm_db
import tracing

LOCAL = os.environ.get("MEDSCHECK_LOCAL_RXNORM") == "1"
RXNAV = "https://rxnav.nlm.nih.gov/REST"
RXTERMS = "https://clinicaltables.nlm.nih.gov/api/rxterms/v3/search"
HEADERS = {"User-Agent": "medscheck-poc/0.1"}
TIMEOUT = 30  # openFDA searches can take several seconds
WORKERS = 5  # RxNav allows 20 requests per second per IP
log = logging.getLogger("medscheck.ingredients")


def rxnorm_url(rxcui: str) -> str:
    return f"https://mor.nlm.nih.gov/RxNav/search?searchBy=RXCUI&searchTerm={rxcui}"


class SourceUnavailable(Exception):
    """RxNorm could not be reached or gave an unexpected answer."""


def _get(url: str, missing_ok: bool = False) -> dict | None:
    """GET a JSON URL. With missing_ok, a 404 (openFDA's "no matches") returns None."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if missing_ok and e.code == 404:
            return None
        raise SourceUnavailable() from None
    except Exception:
        # Drop the original error: its URL would contain the medicine name.
        raise SourceUnavailable() from None


def _tidy(display: str) -> str:
    """Same as tidy() in poc/web/src/App.jsx: 'metFORMIN XR (Oral Pill)' -> 'Metformin Xr'."""
    base = re.sub(r"\s*\([^)]*\)\s*$", "", display).lower()
    return re.sub(r"(^|[/\s-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), base)


def _find_rxcui(name: str) -> str | None:
    """Exact or normalized RxNorm match, then an exact RxTerms display-name match."""
    q = urllib.parse.quote(name)
    ids = _get(f"{RXNAV}/rxcui.json?search=2&name={q}").get("idGroup", {}).get("rxnormId", [])
    if ids:
        return ids[0]
    # RxTerms names, as the page shows them, don't always match RxNorm (e.g. "Toprol Xr").
    data = _get(f"{RXTERMS}?maxList=50&ef=RXCUIS&terms={q}")
    displays = data[1] if len(data) > 1 else []
    rxcuis = (data[2] or {}).get("RXCUIS", []) if len(data) > 2 else []
    for display, ids in zip(displays, rxcuis):
        if ids and _tidy(display).lower() == name.lower():
            return ids[0]
    return None


def _ingredients(rxcui: str) -> list[dict]:
    props = _get(f"{RXNAV}/rxcui/{rxcui}/properties.json").get("properties") or {}
    if props.get("tty") == "IN":
        return [{"name": props["name"], "rxcui": rxcui}]
    related = _get(f"{RXNAV}/rxcui/{rxcui}/related.json?tty=IN").get("relatedGroup", {})
    found = {c["rxcui"]: c["name"] for g in related.get("conceptGroup", []) or []
             for c in g.get("conceptProperties", []) or []}
    return [{"name": n, "rxcui": i} for i, n in sorted(found.items(), key=lambda x: x[1])]


def _local(name: str) -> list[dict] | None:
    try:
        return rxnorm_db.find(name)
    except (rxnorm_db.DatabaseMissing, sqlite3.Error) as e:
        # Stop here. Going online instead would send out names that were meant to stay on this server.
        log.error("Local RxNorm can't be read: %s: %s", type(e).__name__, e)
        raise SourceUnavailable() from None


def lookup(name: str) -> list[dict] | None:
    """Ingredients for one medicine name, or None if RxNorm doesn't know it."""
    if LOCAL:
        with tracing.step("look up name: local RxNorm", "RETRIEVER") as step:
            found = _local(name)
            step.note(input=name, output=found or "not in the local copy, or not certain")
        if found:
            return found
    with tracing.step("look up name: NLM online", "RETRIEVER") as step:
        rxcui = _find_rxcui(name)
        found = _ingredients(rxcui) or None if rxcui else None
        step.note(input=name, output=found or "not known")
    return found


def check(names: list[str]) -> dict:
    """Look up every name and group medicines that share an ingredient.

    Raises SourceUnavailable if any lookup fails, so no partial result is ever shown.
    """
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        # Each thread gets a copy of the context, so that a trace shows these steps under their list.
        found = list(pool.map(lambda job: job[0].run(lookup, job[1]), [(copy_context(), n) for n in names]))

    by_ingredient: dict[str, dict] = {}
    for name, ings in zip(names, found):
        for ing in ings or []:
            entry = by_ingredient.setdefault(ing["rxcui"], {"ingredient": ing, "medicines": []})
            if name not in entry["medicines"]:
                entry["medicines"].append(name)

    duplicates = [
        {**e, "source_url": rxnorm_url(e["ingredient"]["rxcui"])}
        for e in sorted(by_ingredient.values(), key=lambda e: e["ingredient"]["name"])
        if len(e["medicines"]) > 1
    ]
    return {
        "ingredients": dict(zip(names, found)),
        "duplicates": duplicates,
        "not_checked": [n for n, ings in zip(names, found) if ings is None],
    }
