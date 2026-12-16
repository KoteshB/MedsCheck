"""P3: for each pair of medicines, retrieve drug label passages that mention the other one.

Sources (D14 in docs/design-decisions.md):
  - openFDA drug labels (CC0) for the passage text; the link shown is the label's DailyMed page.
  - RxClass (NLM) for each ingredient's drug classes, so class-only warnings are found too.

No model is involved. A passage is returned only because it names the other medicine's
ingredient ("named") or one of its drug classes ("class"). It is not yet checked whether the
passage describes a risk; that is the model's and the verifier's job (P4, P5).

Privacy: openFDA receives ingredient names from RxNorm and RxClass receives RxNorm IDs, one at
a time, never the user's list or typed text. The only thing kept between requests is an
in-memory cache of public label data keyed by ingredient ID. No medicine list is stored or
logged.
"""

import importlib.util
import logging
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import router
import tracing
from ingredients import RXNAV, SourceUnavailable, _get

OPENFDA = "https://api.fda.gov/drug/label.json"
OPENFDA_KEY = os.environ.get("OPENFDA_API_KEY")  # optional: raises the daily limit from 1,000
log = logging.getLogger("medscheck.interactions")
# Packages that the search of all labels and the agents need (requirements-agent.txt).
EXTRA_PACKAGES = ("numpy", "rank_bm25", "google.adk")
LABEL_INDEX = Path(__file__).with_name("label_index.db")


def _missing_packages() -> list[str]:
    missing = []
    for name in EXTRA_PACKAGES:
        try:
            found = importlib.util.find_spec(name) is not None
        except ModuleNotFoundError:  # the parent of a dotted name is missing
            found = False
        if not found:
            missing.append(name)
    return missing


def _switch(name: str) -> bool:
    """On unless set to 0 (D24). Left empty, it is on when the extra packages are installed."""
    value = os.environ.get(name, "").strip()
    if value not in ("", "0", "1"):
        raise RuntimeError(f"{name} must be 0, 1 or empty; got {value!r}")
    if value == "0":
        return False
    missing = _missing_packages()
    if missing and value == "1":
        raise RuntimeError(f"{name}=1 needs the packages in requirements-agent.txt ({', '.join(missing)} "
                           "missing): .venv/bin/pip install -r requirements-agent.txt")
    if missing:
        log.warning("%s is off: the packages in requirements-agent.txt are not installed (%s missing). "
                    "Install them with .venv/bin/pip install -r requirements-agent.txt", name, ", ".join(missing))
        return False
    return True


# Also search all labels of both ingredients when their chosen labels say nothing (D19).
DEEP_SEARCH = _switch("MEDSCHECK_DEEP_SEARCH")
# Also ask the investigator agents about serious risks that both labels warn about (D20). They
# use the search of all labels, so they are on only when it is.
if DEEP_SEARCH:
    AGENT = _switch("MEDSCHECK_AGENT")
elif os.environ.get("MEDSCHECK_AGENT", "").strip() == "1":
    raise RuntimeError("MEDSCHECK_AGENT=1 needs the search of all labels: leave MEDSCHECK_DEEP_SEARCH empty or set it to 1")
else:
    AGENT = False
if DEEP_SEARCH and not LABEL_INDEX.exists():
    log.warning("label_index.db not found: the search of all labels fetches each medicine's labels from "
                "openFDA, 5 to 20 s per medicine the first time, by words only, and the agents cannot use "
                "another medicine's label (D23). How to download or build it: \"Label index\" in poc/README.md")
WORKERS = 4  # openFDA allows 240 requests per minute
CACHE_SECONDS = 24 * 3600
MAX_PASSAGE = 700  # characters
MAX_PASSAGES_PER_PAIR = 4

# Label sections searched, in the order passages are preferred.
SECTIONS = {
    "boxed_warning": "Boxed Warning",
    "contraindications": "Contraindications",
    "warnings_and_cautions": "Warnings and Precautions",
    "warnings": "Warnings",
    "drug_interactions": "Drug Interactions",
    "precautions": "Precautions",
    "do_not_use": "Do not use",
    "ask_doctor_or_pharmacist": "Ask a doctor or pharmacist",
    "stop_use": "Stop use",
}

# How labels usually write a class that RxClass names differently. Hand-made for the PoC.
CLASS_ALIASES = {
    "Nonsteroidal Anti-inflammatory Drug": ["NSAIDs?"],
    "Serotonin Reuptake Inhibitor": ["SSRIs?", "selective serotonin reuptake inhibitors?", "serotonergic drugs"],
    "Serotonin and Norepinephrine Reuptake Inhibitor": ["SNRIs?", "serotonergic drugs"],
    "Angiotensin Converting Enzyme Inhibitor": ["ACE inhibitors?"],
    "Angiotensin 2 Receptor Blocker": ["ARBs?", "angiotensin (II )?receptor blockers?"],
    "Proton Pump Inhibitor": ["PPIs?"],
    "HMG-CoA Reductase Inhibitor": ["statins?"],
    "Platelet Aggregation Inhibitor": ["antiplatelet (agents?|drugs?)"],
    "Aldosterone Antagonist": ["potassium[- ]sparing diuretics?", "mineralocorticoid receptor antagonists?"],
    "Thiazide Diuretic": ["thiazides?", "diuretics?"],
    "Loop Diuretic": ["diuretics?"],
    "Opioid Agonist": ["opioids?"],
    "Benzodiazepine": ["benzodiazepines?", "CNS depressants?"],
    "Vitamin K Antagonist": ["anticoagulants?", "coumarins?"],
    "Nitrate Vasodilator": ["nitrates?", "nitric oxide donors?"],
    "Phosphodiesterase 5 Inhibitor": ["PDE-?5 inhibitors?"],
    "Cardiac Glycoside": ["digitalis glycosides?", "cardiac glycosides?"],
    "Fluoroquinolone Antibacterial": ["fluoroquinolones?", "quinolones?"],
    "Azole Antifungal": ["azole antifungals?", "azoles?"],
    "beta-Adrenergic Blocker": ["beta[- ]?(adrenergic[- ])?block(er|ing (agent|drug|medication))s?"],
}
# Ingredients that RxClass gives no useful class for. Hand-made for the PoC.
# Labels name the mineral, not the salt: "products containing calcium, iron, or zinc". The second
# half of the first pattern skips the body's own iron ("iron deficiency", "iron overload").
_IRON = [r"iron(?![- ](deficien|overload|stores?|metabolism|poisoning|toxicity|binding))",
         "multivalent cations?"]
INGREDIENT_TERMS = {
    "ferrous sulfate": _IRON,
    "ferrous gluconate": _IRON,
    "ferrous fumarate": _IRON,
    "potassium chloride": ["potassium supplements?", "potassium[- ]containing", "salt substitutes?",
                           "potassium supplementation"],
    "calcium carbonate": ["antacids?", "calcium supplements?", "multivalent cations?"],
}

_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _cached(key: str, fetch):
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = fetch()
    with _lock:
        _cache[key] = (time.time(), value)
    return value


# ---------- drug classes ----------

def _plural(word_pattern: str) -> str:
    return word_pattern + "s?" if not word_pattern.endswith("s?") else word_pattern


def _class_patterns(class_name: str) -> list[str]:
    words = [re.escape(w) for w in class_name.split()]
    base = r"[- ]".join(words).replace(r"\-", "[- ]")
    pats = [_plural(base)]
    pats += CLASS_ALIASES.get(class_name, [])
    return pats


def classes(ing: dict) -> dict:
    """{'names': [...], 'patterns': [...]} for one ingredient, from RxClass plus the tables above."""
    def fetch():
        q = f"{RXNAV}/rxclass/class/byRxcui.json?rxcui={ing['rxcui']}&relaSource=FDASPL"
        data = _get(q) or {}
        names = sorted({c["rxclassMinConceptItem"]["className"]
                        for c in data.get("rxclassDrugInfoList", {}).get("rxclassDrugInfo", [])
                        if c["rxclassMinConceptItem"]["classType"] in ("EPC", "CHEM")})
        return names
    names = _cached("class:" + ing["rxcui"], fetch)
    pats = [p for n in names for p in _class_patterns(n)] + INGREDIENT_TERMS.get(ing["name"].lower(), [])
    return {"names": names, "patterns": pats}


# ---------- labels ----------

def _single(label: dict, ingredient: str) -> bool:
    """Is this a label of this ingredient alone? The substance or the generic name must start with
    it: "esomeprazole magnesium" is a label of esomeprazole, not of magnesium (D18)."""
    of = label.get("openfda", {})
    subs = of.get("substance_name", [])
    gens = [g.lower() for g in of.get("generic_name", [])]
    first = ingredient.split()[0].lower()
    return (len(subs) == 1 and bool(gens)
            and (subs[0].lower().startswith(first) or all(g.startswith(first) for g in gens))
            and all(first in g and " and " not in g and "," not in g and "/" not in g for g in gens))


def _homeopathic(label: dict) -> bool:
    """openFDA files homeopathic products under "HUMAN OTC DRUG", with the same ingredient name."""
    return any("homeopath" in text.lower() for value in label.values() if isinstance(value, list)
               for text in value if isinstance(text, str))


def _search(query: str) -> list[dict]:
    url = f"{OPENFDA}?search={urllib.parse.quote(query)}&limit=50"
    if OPENFDA_KEY:
        url += "&api_key=" + urllib.parse.quote(OPENFDA_KEY)
    data = _get(url, missing_ok=True)
    return (data or {}).get("results", [])


def choose_label(ingredient: str) -> dict | None:
    """One label per ingredient (rule from the P1 spike, D14), for this ingredient alone:
    1. prescription, original-brand (NDA), taken by mouth;
    2. prescription, taken by mouth, with a Drug Interactions section;
    3. steps 1 and 2 for any route (for medicines with no oral form);
    4. prescription, by mouth and then any route, with a Precautions section: older labels put
       interactions there instead of in a section of their own (D18);
    5. over the counter.
    Within a step, prefer a Drug Interactions section, then the newest label. Homeopathic
    products are skipped: their labels say nothing about the medicine at a normal dose (D18).
    """
    g = f'openfda.generic_name:"{ingredient}"'
    rx = 'openfda.product_type:"HUMAN PRESCRIPTION DRUG"'
    oral = 'openfda.route:"ORAL"'
    nda = "openfda.application_number:NDA*"
    ddi = "_exists_:drug_interactions"
    steps = [
        f"{g} AND {rx} AND {oral} AND {nda}",
        f"{g} AND {rx} AND {oral} AND {ddi}",
        f"{g} AND {rx} AND {nda}",
        f"{g} AND {rx} AND {ddi}",
        f"{g} AND {rx} AND {oral} AND _exists_:precautions",
        f"{g} AND {rx} AND _exists_:precautions",
        f'{g} AND openfda.product_type:"HUMAN OTC DRUG"',
    ]
    for q in steps:
        pool = [l for l in _search(q) if _single(l, ingredient) and not _homeopathic(l)]
        if pool:
            return max(pool, key=lambda l: ("drug_interactions" in l, l.get("effective_time", "")))
    return None


def _split(text: str) -> list[str]:
    """Split a section into passages: by numbered subsection, then whole sentences up to
    MAX_PASSAGE characters. Run-on text (flattened tables) is cut at spaces as a last resort."""
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?=\b\d{1,2}\.\d{1,2} [A-Z][a-z])", text)
    out = []
    for part in parts:
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", part.strip())
        chunk = ""
        for s in sentences:
            while len(s) > MAX_PASSAGE:  # no sentence break: cut at a space
                cut = s.rfind(" ", 0, MAX_PASSAGE)
                cut = cut if cut > 0 else MAX_PASSAGE
                if chunk:
                    out.append(chunk)
                    chunk = ""
                out.append(s[:cut])
                s = s[cut:].strip()
            if chunk and len(chunk) + 1 + len(s) > MAX_PASSAGE:
                out.append(chunk)
                chunk = s
            else:
                chunk = f"{chunk} {s}".strip()
        if chunk:
            out.append(chunk)
    return [p for p in out if len(p) > 20]


def source_record(label: dict, ingredient: str, sections: dict = SECTIONS) -> dict:
    """Title, link and passages of one label. What users see as the source comes from here."""
    brand = (label.get("openfda", {}).get("brand_name") or [ingredient])[0]
    return {
        "ingredient": ingredient,
        "title": f"{brand} ({ingredient}) drug label",
        "url": f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={label.get('set_id')}",
        "updated": label.get("effective_time"),
        "passages": [{"section": sections[k], "text": p}
                     for k in sections if k in label
                     for p in _split(" ".join(label[k]))],
    }


def label_record(ing: dict) -> dict | None:
    """Our source record for one ingredient: title, link and passages. Cached for a day."""
    def fetch():
        label = choose_label(ing["name"])
        if label is None:
            return None
        return source_record(label, ing["name"])
    return _cached("label:" + ing["rxcui"], fetch)


# ---------- pairs ----------

def _terms(ing: dict, cls: dict) -> list[tuple[str, str]]:
    """(match kind, regex) for finding this ingredient in another label."""
    named = [("named", re.escape(ing["name"]))]
    return named + [("class", p) for p in cls["patterns"]]


def _find(record: dict, terms: list[tuple[str, str]]) -> list[dict]:
    hits = []
    for p in record["passages"]:
        for kind, pat in terms:
            m = re.search(rf"\b{pat}\b", p["text"], re.I)
            if m:
                hits.append({**p, "match": kind, "term": m.group(0)})
                break
    return hits


def _passage(x: dict, y: dict, source: dict, hit: dict) -> dict:
    """One result: a passage from a label of x that mentions y. source has the label's title and link."""
    return {"label_of": x["name"], "mentions": y["name"], "title": source["title"], "url": source["url"],
            "updated": source["updated"], "section": hit["section"], "text": hit["text"],
            "match": hit["match"], "term": hit["term"]}


def _search_all_labels(ings: dict, cls: dict, a_ids: set, b_ids: set) -> list[dict]:
    import label_index  # here, so the API runs without requirements-agent.txt
    found = []
    for x_ids, y_ids in ((a_ids, b_ids), (b_ids, a_ids)):
        for x in x_ids:
            for y in y_ids - x_ids:
                hits = label_index.find_pair(ings[x], ings[y], _terms(ings[y], cls[y]))
                found += [_passage(ings[x], ings[y], hit, hit) for hit in hits]
    return found


def _investigate(results: list[dict], plans: list[dict], ings: dict, spans: list) -> None:
    """Run the agents for the risks the router chose, and add the passages they found (D20)."""
    import investigator  # here, so the API runs without requirements-agent.txt

    jobs = [(result, span, ings[x], ings[y], risk) for result, plan, span in zip(results, plans, spans)
            for (x, y), risks in plan.items() for risk in risks]

    def run(job):
        with job[1].active(), tracing.step(f"agents: {job[4]}", "AGENT") as span:
            try:
                found = investigator.investigate(*job[2:])
            except investigator.AgentUnavailable as e:
                span.note(output=f"did not finish: {e}")
                return str(e)
            span.note(input=f"{job[2]['name']} + {job[3]['name']}: {job[4]}", gate_or_review=found["problems"],
                      review_form=found["review"],
                      output="found" if found["passages"] else "rejected by the reviewer" if found["rejected"] else "nothing found")
            span.passages(found["passages"])
            return found

    with ThreadPoolExecutor(max_workers=8) as pool:
        runs = list(pool.map(run, jobs))
    for (result, *_), found in zip(jobs, runs):
        if isinstance(found, str):  # already logged by the investigator
            result["agent_failed"] = True
            result["agent_errors"].append(found)
            continue
        result["agent_runs"].append(found)
        if found["passages"]:
            result["passages"] = result["passages"] + found["passages"]
            result["labels_checked"] = sorted({*result["labels_checked"], *(p["title"] for p in found["passages"])})
            if "agent" not in (result["route"] or ""):
                result["route"] = f"{result['route']}, agent" if result["route"] else "agent"


def check(medicines: list[dict]) -> list[dict]:
    """medicines: [{'name': ..., 'ingredients': [{'name', 'rxcui'}, ...]}] for found medicines.

    Returns one entry per pair of medicines with the passages found, best first. Raises
    SourceUnavailable if a source can't be reached, so no partial result is shown.
    """
    ings = {i["rxcui"]: i for m in medicines for i in m["ingredients"]}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        records = dict(zip(ings, pool.map(label_record, ings.values())))
        cls = dict(zip(ings, pool.map(classes, ings.values())))

    results, plans, spans = [], [], []
    for a, b in combinations(medicines, 2):
        a_ids = {i["rxcui"] for i in a["ingredients"]}
        b_ids = {i["rxcui"] for i in b["ingredients"]}
        span = tracing.open_span(f"{a['name']} + {b['name']}")
        spans.append(span)
        passages, seen = [], set()
        for x_ids, y_ids in ((a_ids, b_ids), (b_ids, a_ids)):
            for x in x_ids:
                rec = records.get(x)
                if rec is None:
                    continue
                for y in y_ids - x_ids:  # a shared ingredient is P2's job, not an interaction
                    for hit in _find(rec, _terms(ings[y], cls[y])):
                        key = (rec["url"], hit["text"])
                        if key in seen:
                            continue
                        seen.add(key)
                        passages.append(_passage(ings[x], ings[y], rec, hit))
        route = "one label" if passages else None
        with span.active(), tracing.step("search: one label", "RETRIEVER") as step:
            step.note(input=f"{a['name']} + {b['name']}", labels=[records[x]["title"] for x in a_ids | b_ids if records.get(x)],
                      output=f"{len(passages)} passages")
            step.passages(passages)
        decisions = []
        deeper = router.after_one_label(passages, DEEP_SEARCH)
        if deeper:
            decisions.append(deeper)
            with span.active(), tracing.step(f"router: {deeper.step}") as step:
                step.note(output=deeper.reason)
            with span.active(), tracing.step("search: all labels", "RETRIEVER") as step:
                passages = _search_all_labels(ings, cls, a_ids, b_ids)
                step.note(input=f"{a['name']} + {b['name']}", output=f"{len(passages)} passages")
                step.passages(passages)
            route = "all labels" if passages else None
        order = list(SECTIONS.values())
        passages.sort(key=lambda p: (p["match"] != "named", order.index(p["section"])))
        passages = passages[:MAX_PASSAGES_PER_PAIR]
        labels_checked = sorted({records[x]["title"] for x in a_ids | b_ids if records.get(x)}
                                | {p["title"] for p in passages})
        results.append({
            "medicines": [a["name"], b["name"]],
            "passages": passages,
            "route": route,  # which search found them
            "labels_checked": labels_checked,
            "agent_runs": [],  # one per risk the agents looked into; not sent to the page
            "agent_failed": False,
            "agent_errors": [],  # why; not sent to the page
        })
        plan = router.after_search(passages, [(x, y) for x in a_ids - b_ids for y in b_ids - a_ids], ings, records, AGENT)
        results[-1]["decisions"] = [(d.step, d.reason) for d in [*decisions, plan]]  # not sent to the page
        plans.append(plan.risks)
        with span.active(), tracing.step(f"router: {plan.step}") as step:
            step.note(output=plan.reason)
    if any(plans):
        _investigate(results, plans, ings, spans)
    for result, span in zip(results, spans):
        span.note(input=" + ".join(result["medicines"]), route=result["route"] or "nothing found",
                  output=f"{len(result['passages'])} passages, route: {result['route'] or 'nothing found'}")
        span.end()
    return results


__all__ = ["check", "SourceUnavailable"]
