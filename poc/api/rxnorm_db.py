"""A local copy of RxNorm: medicine name -> active ingredients, without asking NLM (D22).

Built once from NLM's "Current Prescribable Content", the RxNorm file that needs no licence:
    https://www.nlm.nih.gov/research/umls/rxnorm/docs/rxnormfiles.html
Run from poc/api, then set MEDSCHECK_LOCAL_RXNORM=1 in .env:
    .venv/bin/python rxnorm_db.py build ~/Downloads/RxNorm_full_prescribe_12072026.zip
    .venv/bin/python rxnorm_db.py find "Tylenol Pm"

NLM publishes a new file every month. Build again to update. The zip and the database stay out of git.

Two tables answer everything, with plain SQL and no model:
    names        every name of a medicine, in lower case -> RxNorm id
    ingredients  RxNorm id -> its active ingredients
The file holds public reference data only. Lookups are not stored or logged.

find() never guesses. It returns None when the file doesn't have the name, or when the name
could mean different ingredients. ingredients.py then asks NLM's online service, as before.
The file leaves out medicines that are not sold in the US now, and some synonyms.
"""

import io
import os
import re
import sqlite3
import sys
import zipfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path

DB = Path(__file__).with_name("rxnorm.db")

# Dose forms ("Oral Tablet") are not medicines.
NOT_MEDICINES = {"DF", "DFG"}
# How to get from a medicine one step closer to its ingredients, by RxNorm's name for the link.
# Example: Tylenol 500 MG Oral Tablet -consists_of-> acetaminophen 500 MG -has_ingredient-> acetaminophen
STEPS = {
    "has_ingredient", "has_ingredients", "has_part", "form_of", "tradename_of", "consists_of", "contains",
    "has_precise_ingredient",
}


class DatabaseMissing(Exception):
    """rxnorm.db has not been built."""


def norm(name: str) -> str:
    """Lower case, single spaces, and no spaces around "/", which names write both ways."""
    return re.sub(r"\s*/\s*", "/", re.sub(r"\s+", " ", name)).strip().lower()


def _rows(z: zipfile.ZipFile, file: str):
    path = next(n for n in z.namelist() if n.upper().endswith("/" + file))
    with z.open(path) as f:
        for line in io.TextIOWrapper(f, encoding="utf-8"):
            yield line.rstrip("\n").split("|")


def build(zip_path: str, db: Path = DB) -> dict:
    """Read the zip into a new file, and replace the old one only when it is complete."""
    names, ingredient, types = set(), {}, {}
    with zipfile.ZipFile(zip_path) as z:
        for r in _rows(z, "RXNCONSO.RRF"):
            rxcui, source, tty, text = r[0], r[11], r[12], r[14]
            if source == "RXNORM" and tty not in NOT_MEDICINES or (source, tty) == ("MTHSPL", "SU"):
                names.add((norm(text), rxcui))
            if source == "RXNORM" and tty not in ("SY", "TMSY", "PSN"):
                types[rxcui] = tty
                if tty == "IN":
                    ingredient[rxcui] = text
        steps = defaultdict(set)
        for r in _rows(z, "RXNREL.RRF"):
            to, rela, start = r[0], r[7], r[4]  # the file reads right to left: "start rela to"
            # A brand links to its ingredients directly. Its other links lead to products that
            # contain it, so they are not followed.
            if rela in STEPS and to and start and types.get(to) != "BN" and types.get(start) != "IN":
                steps[start].add(to)
        version = re.search(r"\w+ \d+, \d{4}", next(
            z.read(n).decode("utf-8", "replace") for n in z.namelist() if "readme" in n.lower()))

    found: dict[str, frozenset] = {}

    def ingredients_of(rxcui: str, path: tuple = ()) -> frozenset:
        if rxcui in ingredient:
            return frozenset([rxcui])
        if rxcui not in found:
            if rxcui in path:
                return frozenset()
            found[rxcui] = frozenset().union(*(ingredients_of(s, path + (rxcui,)) for s in steps[rxcui]))
        return found[rxcui]

    new = db.with_suffix(".new")
    new.unlink(missing_ok=True)
    with closing(sqlite3.connect(new)) as con, con:
        con.executescript("""
            CREATE TABLE names (name TEXT, rxcui TEXT);
            CREATE TABLE ingredients (rxcui TEXT, ingredient_rxcui TEXT, ingredient TEXT);
            CREATE TABLE brands (ingredient_rxcui TEXT, brand TEXT, ingredients INTEGER);
            CREATE TABLE about (version TEXT);""")
        con.execute("INSERT INTO about VALUES (?)", (version.group(0) if version else "unknown",))
        con.executemany("INSERT INTO names VALUES (?, ?)", sorted(names))
        ids = sorted({i for _, i in names})
        con.executemany("INSERT INTO ingredients VALUES (?, ?, ?)",
                        [(i, x, ingredient[x]) for i in ids for x in sorted(ingredients_of(i))])
        con.execute("CREATE INDEX by_name ON names (name)")
        con.execute("CREATE INDEX by_rxcui ON ingredients (rxcui)")
        with zipfile.ZipFile(zip_path) as z:
            brands = {(r[0], r[14]) for r in _rows(z, "RXNCONSO.RRF") if (r[11], r[12]) == ("RXNORM", "BN")}
        con.executemany("INSERT INTO brands VALUES (?, ?, ?)",
                        [(x, name, len(ingredients_of(i))) for i, name in sorted(brands) for x in sorted(ingredients_of(i))])
        con.execute("CREATE INDEX by_ingredient ON brands (ingredient_rxcui)")
    os.replace(new, db)
    return about(db)


def _open(db: Path | None = None) -> sqlite3.Connection:
    db = db or DB
    if not db.exists():
        raise DatabaseMissing(f"{db.name} not found. Build it with: .venv/bin/python rxnorm_db.py build ZIP")
    return sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)  # read-only


def about(db: Path | None = None) -> dict:
    with closing(_open(db)) as con:
        count = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("names", "ingredients", "brands")}
        return {"version": con.execute("SELECT version FROM about").fetchone()[0], **count}


def find(name: str, db: Path | None = None) -> list[dict] | None:
    """The ingredients of one medicine, sorted by name. None: not in the file, or not certain."""
    with closing(_open(db)) as con:
        rows = con.execute(
            "SELECT n.rxcui, i.ingredient_rxcui, i.ingredient FROM names n"
            " LEFT JOIN ingredients i ON i.rxcui = n.rxcui WHERE n.name = ?", (norm(name),)).fetchall()
    meanings = defaultdict(dict)
    for rxcui, ing, text in rows:
        meanings[rxcui].update({ing: text} if ing else {})
    different = {frozenset(m) for m in meanings.values()}
    if len(different) != 1 or not next(iter(different)):
        return None
    return [{"name": t, "rxcui": i} for i, t in sorted(next(iter(meanings.values())).items(), key=lambda x: x[1])]


def brands(ingredient_rxcui: str, db: Path | None = None) -> list[dict]:
    """Brand names of one ingredient. "alone" is false for products with other ingredients too."""
    with closing(_open(db)) as con:
        rows = con.execute("SELECT DISTINCT brand, ingredients FROM brands WHERE ingredient_rxcui = ? ORDER BY ingredients, brand",
                           (ingredient_rxcui,)).fetchall()
    return [{"brand": b, "alone": n == 1} for b, n in rows]


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "build":
        print(build(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "find":
        print(find(sys.argv[2]) or "Not found here, or not certain. The API would ask NLM's online service.")
    else:
        sys.exit(__doc__)
