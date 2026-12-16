"""Label index: every distinct passage from all US labels of an ingredient, searchable.

interactions.py reads one label per ingredient. Labels of the same drug differ, so this index
holds them all. Generics copy each other: metoprolol has 352 labels and 6,688 passages, of which
338 are distinct. Each distinct passage is kept once, from the newest label that has it, with
that label's title, DailyMed link and date.

Search merges two rankings by reciprocal rank fusion:
  - BM25, for exact words such as a drug name;
  - embeddings (OpenAI), for passages that say the same thing in other words.

The only meanings searched for are a few fixed risk descriptions (investigator.RISKS). Their
embeddings are stored in the file too, so a search sends nothing to OpenAI.

Privacy: the file on disk is built only from the list given to the build command, never from what
users ask. An ingredient that is not in it is fetched and kept in memory, like the labels in
interactions.py. Building sends public label text to OpenAI. Searching sends nothing.

Build (from poc/api, after installing requirements-agent.txt):
    .venv/bin/python label_index.py --all FOLDER                every ingredient in openFDA, from its
                                                                bulk label files (*.json.zip,
                                                                open.fda.gov/apis/drug/label/download)
    .venv/bin/python label_index.py --evals                     the medicines in the evals
    .venv/bin/python label_index.py Metoprolol Glipizide        or any names
    .venv/bin/python label_index.py --vectors                   only the vectors that are missing
A build saves the text first, then adds the vectors. Until an ingredient has all its vectors, its
search uses words only. Ingredients already in the file are skipped, so a stopped build can be
resumed. Add --rebuild to fetch them again.
"""

import json
import re
import sqlite3
import sys
import time
import urllib.parse
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

import local_env  # noqa: F401  loads api/.env first; the modules below read settings on import
import ingredients
import interactions as ix

DB = Path(__file__).with_name("label_index.db")  # git-ignored
EMBED_MODEL = "text-embedding-3-small"
BATCH = 200  # passages per request to OpenAI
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


def _bulk_labels(folder: Path) -> list[dict]:
    """The labels of one ingredient each, from openFDA's bulk files, with only the fields used here."""
    keep = ("openfda", "set_id", "effective_time", *SECTIONS)
    types = {"HUMAN PRESCRIPTION DRUG", "HUMAN OTC DRUG"}
    labels = []
    for path in sorted(folder.glob("*.json.zip")):
        with zipfile.ZipFile(path) as z:
            for label in json.loads(z.read(z.namelist()[0]))["results"]:
                of = label.get("openfda", {})
                if (len(of.get("substance_name", [])) == 1 and of.get("generic_name")
                        and types & set(of.get("product_type", [])) and not ix._homeopathic(label)):
                    labels.append({k: label[k] for k in keep if k in label})
    return labels


def _by_ingredient(labels: list[dict]) -> list[tuple[dict, list[dict]]]:
    """(ingredient, its labels, newest first). Ingredients come from RxNorm, by substance name."""
    substances = sorted({l["openfda"]["substance_name"][0] for l in labels})
    with ThreadPoolExecutor(max_workers=ingredients.WORKERS) as pool:
        found = list(pool.map(ingredients.lookup, substances))
    ings = {f[0]["rxcui"]: f[0] for f in found if f and len(f) == 1}
    print(f"{len(labels)} labels, {len(substances)} substances, {len(ings)} RxNorm ingredients")
    by_first_word = defaultdict(list)
    for ing in ings.values():
        by_first_word[_tokens(ing["name"])[0]].append(ing)
    groups = defaultdict(list)
    for label in labels:  # the same test as _all_labels: the name, as whole words, in the generic name
        generic = " ".join(_tokens(" | ".join(label["openfda"]["generic_name"])))
        for ing in {i["rxcui"]: i for w in generic.split() for i in by_first_word.get(w, [])}.values():
            if f" {' '.join(_tokens(ing['name']))} " in f" {generic} " and ix._single(label, ing["name"]):
                groups[ing["rxcui"]].append(label)
    return [(ings[r], sorted(g, key=lambda l: l.get("effective_time", ""), reverse=True)[:MAX_LABELS])
            for r, g in sorted(groups.items(), key=lambda x: ings[x[0]]["name"])]


def distinct_passages(ing: dict, labels: list[dict] | None = None) -> list[dict]:
    """Passages of all labels, newest label first, each distinct text once. Fetches the labels
    from openFDA unless they are given.

    Two passages are the same if their letters are: labels that copy each other differ in
    section numbers, spacing and punctuation.
    """
    found: dict[str, dict] = {}
    for label in _all_labels(ing["name"]) if labels is None else labels:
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
    """One unit-length vector per text. Waits when OpenAI says it is too fast, but not when the
    account has no credits left: waiting would never help."""
    from openai import OpenAI, RateLimitError
    client, vectors = OpenAI(), []
    for start in range(0, len(texts), BATCH):
        for attempt in range(30):
            try:
                data = client.embeddings.create(model=EMBED_MODEL, input=texts[start:start + BATCH]).data
                break
            except RateLimitError as e:
                if attempt == 29 or e.type == "insufficient_quota":
                    raise
                print(f"  OpenAI asks to slow down, waiting 10 s: {e.code}", flush=True)
                time.sleep(10)
        vectors += [d.embedding for d in data]
    return np.asarray(vectors, dtype=np.float32).reshape(len(texts), -1)


def build(ings: list[dict], labels: dict[str, list[dict]] | None = None) -> None:
    """Write the text of these ingredients' passages to the file, replacing what it holds for them.
    The search by words works from here on. add_vectors() adds the search by meaning.

    labels: each ingredient's labels by RxCUI. Fetched from openFDA if not given.
    """
    def fetch(ing):
        return ing, distinct_passages(ing, labels[ing["rxcui"]] if labels else None)

    with sqlite3.connect(DB, timeout=60) as db, ThreadPoolExecutor(max_workers=ix.WORKERS) as pool:
        db.execute("CREATE TABLE IF NOT EXISTS ingredient (rxcui TEXT PRIMARY KEY, name TEXT, built TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS passage (rxcui TEXT, section TEXT, text TEXT, title TEXT, "
                   "url TEXT, updated TEXT, copies INTEGER, vector BLOB)")
        db.execute("CREATE INDEX IF NOT EXISTS passage_rxcui ON passage (rxcui)")
        for ing, passages in pool.map(fetch, ings):
            db.execute("DELETE FROM passage WHERE rxcui = ?", (ing["rxcui"],))
            db.executemany("INSERT INTO passage VALUES (?,?,?,?,?,?,?,NULL)",
                           [(ing["rxcui"], p["section"], p["text"], p["title"], p["url"], p["updated"], p["copies"])
                            for p in passages])
            db.execute("INSERT OR REPLACE INTO ingredient VALUES (?,?,date('now'))", (ing["rxcui"], ing["name"]))
            db.commit()
            print(f"  {ing['name']:22} {len(passages):5} distinct of {sum(p['copies'] for p in passages):6} passages", flush=True)


def add_vectors() -> None:
    """Embed every passage that has no vector yet. Saved after each request, so it can be resumed."""
    with sqlite3.connect(DB, timeout=60) as db:
        missing = db.execute("SELECT rowid, section, text FROM passage WHERE vector IS NULL ORDER BY rxcui").fetchall()
        print(f"{len(missing)} passages need a vector", flush=True)
        for start in range(0, len(missing), BATCH):
            rows = missing[start:start + BATCH]
            vectors = embed([f"{section}: {text}" for _, section, text in rows])
            db.executemany("UPDATE passage SET vector = ? WHERE rowid = ?",
                           [(v.astype(np.float16).tobytes(), row[0]) for row, v in zip(rows, vectors)])
            db.commit()
            if start // BATCH % 25 == 0:
                print(f"  {start + len(rows)} of {len(missing)}", flush=True)


# ---------- search ----------

def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _load(ing: dict) -> dict:
    """This ingredient's passages, ready to search: from the file, or fetched and kept in memory."""
    def fetch():
        passages, vectors, stored = [], None, False
        if DB.exists():
            with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as db:
                rows = db.execute("SELECT section, text, title, url, updated, copies, vector FROM passage "
                                  "WHERE rxcui = ?", (ing["rxcui"],)).fetchall()
                stored = db.execute("SELECT 1 FROM ingredient WHERE rxcui = ?", (ing["rxcui"],)).fetchone()
            passages = [dict(zip(("section", "text", "title", "url", "updated", "copies"), r)) for r in rows]
            if rows and all(r[6] for r in rows):  # otherwise the search uses words only
                vectors = np.stack([np.frombuffer(r[6], dtype=np.float16) for r in rows]).astype(np.float32)
        if not stored:
            passages = distinct_passages(ing)
        for n, p in enumerate(passages):
            p["n"] = n
        return {"passages": passages, "vectors": vectors,
                "bm25": BM25Okapi([_tokens(p["text"]) for p in passages]) if passages else None}
    return ix._cached("index:" + ing["rxcui"], fetch)


def passages(ing: dict) -> list[dict]:
    """All distinct passages of this ingredient's labels."""
    return _load(ing)["passages"]


def mentions(ing: dict, exclude: set[str] = frozenset()) -> list[dict]:
    """Passages from the labels of OTHER ingredients that name this one, as whole words (D23).

    Some facts stand only in another medicine's label. No label of dextromethorphan alone says it
    raises serotonin activity; methylene blue's label does. The index holds single-ingredient
    labels only (_by_ingredient), so such a passage is about this ingredient taken alongside the
    labelled one, never about a product that contains both.

    exclude: ingredient ids whose labels don't count. The other medicine of the pair is always
    excluded: a passage in its own label that names this one is the job of the first search.
    """
    if not DB.exists():
        return []

    def fetch():
        word = re.compile(rf"\b{re.escape(ing['name'])}\b", re.I)
        with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as db:
            rows = db.execute(
                "SELECT i.rxcui, i.name, p.section, p.text, p.title, p.url, p.updated FROM passage p "
                "JOIN ingredient i USING (rxcui) WHERE p.text LIKE ? AND i.rxcui <> ?",
                (f"%{ing['name']}%", ing["rxcui"])).fetchall()
        found, keys = [], set()
        for rxcui, name, section, text, title, url, updated in rows:
            key = re.sub(r"[^a-z]+", " ", text.lower()).strip()
            if key in keys or not word.search(text):
                continue
            keys.add(key)
            found.append({"n": len(found), "rxcui": rxcui, "label_of": name, "section": section,
                          "text": text, "title": title, "url": url, "updated": updated})
        return found

    return [p for p in ix._cached("mentions:" + ing["rxcui"], fetch) if p["rxcui"] not in exclude]


def store_meanings(texts: list[str]) -> None:
    """Embed fixed query texts once and keep them in the file."""
    if not texts:
        return
    with sqlite3.connect(DB, timeout=60) as db:
        db.execute("CREATE TABLE IF NOT EXISTS meaning (text TEXT PRIMARY KEY, vector BLOB)")
        db.executemany("INSERT OR REPLACE INTO meaning VALUES (?,?)",
                       [(t, v.astype(np.float16).tobytes()) for t, v in zip(texts, embed(texts))])


def _meaning(text: str) -> np.ndarray | None:
    """The stored embedding of a query text. None if it isn't stored: the search uses words only."""
    if not DB.exists():
        return None
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'meaning'").fetchone():
            return None
        row = db.execute("SELECT vector FROM meaning WHERE text = ?", (text,)).fetchone()
    return np.frombuffer(row[0], dtype=np.float16).astype(np.float32) if row else None


def search(ing: dict, query: str, only=None) -> list[dict]:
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
    meaning = _meaning(query) if index["vectors"] is not None else None
    if meaning is not None:
        closeness = index["vectors"] @ meaning + off
        rankings.append([int(i) for i in np.argsort(-closeness)[:POOL] if np.isfinite(closeness[i])])
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, i in enumerate(ranking):
            fused[i] = fused.get(i, 0) + 1 / (60 + rank)  # reciprocal rank fusion
    return [index["passages"][i] for i in sorted(fused, key=lambda i: -fused[i])]


def find_pair(x: dict, y: dict, terms: list[tuple[str, str]]) -> list[dict]:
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

    ranked = search(x, f"{y['name']} interaction risk", only=names_y)
    return [matches[p["n"]] for p in ranked]


def main() -> int:
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    labels = None
    if "--all" in sys.argv:
        if len(names) != 1 or not any(Path(names[0]).glob("*.json.zip")):
            print("--all needs the folder that holds openFDA's label files (*.json.zip).")
            return 1
        groups = _by_ingredient(_bulk_labels(Path(names[0])))
        found = {ing["rxcui"]: ing for ing, _ in groups}
        labels = {ing["rxcui"]: group for ing, group in groups}
    if "--evals" in sys.argv:
        from eval_hard_pairs import PAIRS
        from eval_interactions import KNOWN, NONE_EXPECTED
        names += [n for p in PAIRS + KNOWN + NONE_EXPECTED for n in p[:2]]
    if not names and "--vectors" not in sys.argv:
        print(__doc__)
        return 1
    if labels is None:
        found = {i["rxcui"]: i for n in sorted(set(names)) for i in ingredients.lookup(n) or []}
    if DB.exists() and "--rebuild" not in sys.argv:
        with sqlite3.connect(DB) as db:
            for (rxcui,) in db.execute("SELECT rxcui FROM ingredient").fetchall():
                found.pop(rxcui, None)
    print(f"Building {DB.name}: {len(found)} ingredients to add")
    build(list(found.values()), labels)
    print(f"{DB.stat().st_size / 1e6:.0f} MB")
    from openai import OpenAIError
    from investigator import RISKS  # here, because investigator imports this module
    try:
        store_meanings([r["meaning"] for r in RISKS.values() if _meaning(r["meaning"]) is None])
        add_vectors()
    except OpenAIError as e:
        print(f"The text is saved, but not every passage has a vector. Run again with --vectors.\n{type(e).__name__}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
