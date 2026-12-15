"""Label index: every distinct passage from all US labels of an ingredient, searchable.

interactions.py reads one label per ingredient. Labels of the same drug differ, so this index
holds them all. Generics copy each other: metoprolol has 352 labels and 6,688 passages, of which
338 are distinct. Each distinct passage is kept once, from the newest label that has it, with
that label's title, DailyMed link and date.

Search merges two rankings by reciprocal rank fusion:
  - BM25, for exact words such as a drug name;
  - embeddings (OpenAI), for passages that say the same thing in other words.

Privacy: the file on disk is built only from the list given to the build command, never from what
users ask. An ingredient that is not in it is fetched and kept in memory, like the labels in
interactions.py. Building sends public label text to OpenAI. Searching sends only the query text,
and nothing when use_vectors is False.

Build (from poc/api, after installing requirements-agent.txt):
    .venv/bin/python label_index.py --evals                     the medicines in the evals
    .venv/bin/python label_index.py Metoprolol Glipizide        or any names
Ingredients already in the file are skipped, so a stopped build can be resumed. Add --rebuild to
fetch them again.
"""

import re
import sqlite3
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

import local_env  # noqa: F401  loads api/.env first; the modules below read settings on import
import ingredients
import interactions as ix

DB = Path(__file__).with_name("label_index.db")  # git-ignored
EMBED_MODEL = "text-embedding-3-small"
MAX_LABELS = 1000  # newest first, per ingredient
PAGE = 100
POOL = 50  # passages taken from each ranking before merging
# Adverse Reactions is indexed for the investigator agent. The pair search does not use it.
SECTIONS = {**ix.SECTIONS, "adverse_reactions": "Adverse Reactions"}


# ---------- build ----------

def _all_labels(ingredient: str) -> list[dict]:
    # Prescription and over the counter only, as in interactions.choose_label. Without it, digoxin
    # would include DigiFab, its antidote, which openFDA files as a plasma derivative.
    query = urllib.parse.quote(f'openfda.generic_name:"{ingredient}" AND (openfda.product_type:'
                               '"HUMAN PRESCRIPTION DRUG" OR openfda.product_type:"HUMAN OTC DRUG")')
    url = f"{ix.OPENFDA}?search={query}&sort=effective_time:desc&limit={PAGE}"
    if ix.OPENFDA_KEY:
        url += "&api_key=" + urllib.parse.quote(ix.OPENFDA_KEY)
    labels = []
    while len(labels) < MAX_LABELS:
        data = ingredients._get(f"{url}&skip={len(labels)}", missing_ok=True)
        if data is None:
            break
        labels += data["results"]
        if len(labels) >= data["meta"]["results"]["total"]:
            break
    return [l for l in labels if ix._single(l, ingredient) and not ix._homeopathic(l)]


def distinct_passages(ing: dict) -> list[dict]:
    """Passages of all labels, newest label first, each distinct text once.

    Two passages are the same if their letters are: labels that copy each other differ in
    section numbers, spacing and punctuation.
    """
    found: dict[str, dict] = {}
    for label in _all_labels(ing["name"]):
        record = ix.source_record(label, ing["name"], SECTIONS)
        for p in record["passages"]:
            key = re.sub(r"[^a-z]+", " ", p["text"].lower()).strip()
            if key in found:
                found[key]["copies"] += 1
            else:
                found[key] = {**p, "title": record["title"], "url": record["url"],
                              "updated": record["updated"], "copies": 1}
    return list(found.values())


def embed(texts: list[str]) -> np.ndarray:
    """One unit-length vector per text."""
    from openai import OpenAI, RateLimitError
    client, vectors = OpenAI(), []
    for start in range(0, len(texts), 200):
        for attempt in range(10):
            try:
                data = client.embeddings.create(model=EMBED_MODEL, input=texts[start:start + 200]).data
                break
            except RateLimitError:  # a limit per minute, which a large build reaches
                if attempt == 9:
                    raise
                time.sleep(20)
        vectors += [d.embedding for d in data]
    return np.asarray(vectors, dtype=np.float32).reshape(len(texts), -1)


def build(ings: list[dict]) -> None:
    """Write these ingredients to the file, replacing what it holds for them."""
    def fetch(ing):
        started = time.time()
        passages = distinct_passages(ing)
        vectors = embed([f"{p['section']}: {p['text']}" for p in passages]) if passages else []
        return ing, passages, vectors, time.time() - started

    with sqlite3.connect(DB) as db, ThreadPoolExecutor(max_workers=ix.WORKERS) as pool:
        db.execute("CREATE TABLE IF NOT EXISTS ingredient (rxcui TEXT PRIMARY KEY, name TEXT, built TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS passage (rxcui TEXT, section TEXT, text TEXT, title TEXT, "
                   "url TEXT, updated TEXT, copies INTEGER, vector BLOB)")
        db.execute("CREATE INDEX IF NOT EXISTS passage_rxcui ON passage (rxcui)")
        for ing, passages, vectors, seconds in pool.map(fetch, ings):
            db.execute("DELETE FROM passage WHERE rxcui = ?", (ing["rxcui"],))
            db.executemany("INSERT INTO passage VALUES (?,?,?,?,?,?,?,?)",
                           [(ing["rxcui"], p["section"], p["text"], p["title"], p["url"], p["updated"],
                             p["copies"], v.astype(np.float16).tobytes()) for p, v in zip(passages, vectors)])
            db.execute("INSERT OR REPLACE INTO ingredient VALUES (?,?,date('now'))", (ing["rxcui"], ing["name"]))
            db.commit()
            print(f"  {ing['name']:22} {len(passages):5} distinct of {sum(p['copies'] for p in passages):6} passages  {seconds:.0f}s", flush=True)


# ---------- search ----------

def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _load(ing: dict) -> dict:
    """This ingredient's passages, ready to search: from the file, or fetched and kept in memory."""
    def fetch():
        passages, vectors = [], None
        if DB.exists():
            with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as db:
                rows = db.execute("SELECT section, text, title, url, updated, copies, vector FROM passage "
                                  "WHERE rxcui = ?", (ing["rxcui"],)).fetchall()
            passages = [dict(zip(("section", "text", "title", "url", "updated", "copies"), r)) for r in rows]
            if rows:
                vectors = np.stack([np.frombuffer(r[6], dtype=np.float16) for r in rows]).astype(np.float32)
        if not passages:
            passages = distinct_passages(ing)
        for n, p in enumerate(passages):
            p["n"] = n
        return {"passages": passages, "vectors": vectors,
                "bm25": BM25Okapi([_tokens(p["text"]) for p in passages]) if passages else None}
    return ix._cached("index:" + ing["rxcui"], fetch)


def search(ing: dict, query: str, use_vectors: bool = True, only=None) -> list[dict]:
    """Passages of this ingredient's labels, best match for the query first.

    only: a test a passage must pass to be ranked at all.
    """
    index = _load(ing)
    allowed = [i for i, p in enumerate(index["passages"]) if only is None or only(p)]
    if not allowed:
        return []
    off = np.full(len(index["passages"]), -np.inf)
    off[allowed] = 0
    scores = index["bm25"].get_scores(_tokens(query)) + off
    rankings = [[int(i) for i in np.argsort(-scores)[:POOL] if scores[i] > 0]]
    if use_vectors:
        if index["vectors"] is None:
            index["vectors"] = embed([f"{p['section']}: {p['text']}" for p in index["passages"]])
        closeness = index["vectors"] @ embed([query])[0] + off
        rankings.append([int(i) for i in np.argsort(-closeness)[:POOL] if np.isfinite(closeness[i])])
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, i in enumerate(ranking):
            fused[i] = fused.get(i, 0) + 1 / (60 + rank)  # reciprocal rank fusion
    return [index["passages"][i] for i in sorted(fused, key=lambda i: -fused[i])]


def find_pair(x: dict, y: dict, terms: list[tuple[str, str]], use_vectors: bool = False) -> list[dict]:
    """Passages from any label of x that name y or y's drug class, best first.

    Code decides what counts as a match, with the same terms as the one-label search. The
    ranking only decides which matches are shown.
    """
    sections = set(ix.SECTIONS.values())
    matches = {}

    def names_y(p):
        hit = ix._find({"passages": [p]}, terms) if p["section"] in sections else []
        if hit:
            matches[p["n"]] = hit[0]
        return bool(hit)

    ranked = search(x, f"{y['name']} interaction risk", use_vectors, only=names_y)
    return [matches[p["n"]] for p in ranked]


def main() -> int:
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--evals" in sys.argv:
        from eval_hard_pairs import PAIRS
        from eval_interactions import KNOWN, NONE_EXPECTED
        names += [n for p in PAIRS + KNOWN + NONE_EXPECTED for n in p[:2]]
    if not names:
        print(__doc__)
        return 1
    found = {i["rxcui"]: i for n in sorted(set(names)) for i in ingredients.lookup(n) or []}
    if DB.exists() and "--rebuild" not in sys.argv:
        with sqlite3.connect(DB) as db:
            for (rxcui,) in db.execute("SELECT rxcui FROM ingredient").fetchall():
                found.pop(rxcui, None)
    print(f"Building {DB.name}: {len(found)} ingredients to add")
    build(list(found.values()))
    print(f"{DB.stat().st_size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
