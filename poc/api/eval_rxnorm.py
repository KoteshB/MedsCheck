"""Local RxNorm against NLM's online service: same ingredients for the same name? (D22)

Looks up every medicine name of the other evals both ways and compares ingredient ids and time.
A name the local copy doesn't have, or isn't sure about, is not an error: the API then asks the
online service. A different answer is an error.

Needs rxnorm.db (rxnorm_db.py) and internet. Free. Run from poc/api:
    .venv/bin/python eval_rxnorm.py
    .venv/bin/python eval_rxnorm.py --random 400    also that many random names from RxNorm (minutes)
"""

import random
import sqlite3
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import local_env  # noqa: F401  loads api/.env first; the modules below read settings on import
import eval_duplicates
import eval_hard_pairs
import eval_interactions
import ingredients
import rxnorm_db


def eval_names() -> list[str]:
    names = [n for case in eval_duplicates.CASES for n in case[0]]
    names += [n for pair in eval_interactions.KNOWN + eval_interactions.NONE_EXPECTED for n in pair]
    names += [n for case in eval_hard_pairs.PAIRS for n in case[:2]]
    return list(dict.fromkeys(names))


def random_names(count: int) -> list[str]:
    with closing(sqlite3.connect(rxnorm_db.DB)) as con:
        names = [n for (n,) in con.execute("SELECT DISTINCT name FROM names WHERE rxcui IN (SELECT rxcui FROM ingredients) ORDER BY name")]
    return random.Random(7).sample(names, count)


def timed(find, name: str):
    start = time.perf_counter()
    for tries_left in (2, 1, 0):  # the online service drops a request now and then
        try:
            return find(name), time.perf_counter() - start
        except ingredients.SourceUnavailable:
            if not tries_left:
                return "unavailable", time.perf_counter() - start


def compare(title: str, names: list[str]) -> int:
    local = [timed(rxnorm_db.find, n) for n in names]
    with ThreadPoolExecutor(ingredients.WORKERS) as pool:
        online = list(pool.map(lambda n: timed(ingredients.lookup, n), names))
    ids = lambda found: {i["rxcui"] for i in found or []}
    rows = list(zip(names, (x for x, _ in local), (x for x, _ in online)))
    down = [n for n, _, o in rows if o == "unavailable"]
    left = [n for n, here, _ in rows if here is None]
    extra = [n for n, here, o in rows if here and not o]
    wrong = [n for n, here, o in rows if here and o and o != "unavailable" and ids(here) != ids(o)]
    same = len(rows) - len(left) - len(extra) - len(wrong) - sum(n in down for n, here, _ in rows if here)
    print(f"{title}: {len(names)} names\n  same ingredients: {same}\n  different: {len(wrong)} {wrong}"
          f"\n  left to the online service: {len(left)} {left[:12]}\n  known here but not online: {len(extra)} {extra[:5]}")
    if down:
        print(f"  online service failed, not compared: {len(down)}")
    print(f"  middle time per name: {statistics.median(t for _, t in local) * 1000:.2f} ms here, "
          f"{statistics.median(t for _, t in online):.2f} s online\n")
    return len(wrong)


def main() -> int:
    ingredients.LOCAL = False  # so that lookup() is the online service
    print("RxNorm copy:", rxnorm_db.about(), "\n")
    wrong = compare("Names of the evals", eval_names())
    if "--random" in sys.argv:
        wrong += compare("Random names", random_names(int(sys.argv[sys.argv.index("--random") + 1])))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
