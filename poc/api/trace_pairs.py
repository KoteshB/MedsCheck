"""Trace a list of medicines in the local Phoenix: what the website would do, step by step (D21).

    .venv/bin/python trace_pairs.py Haloperidol Azithromycin            explained too (about 4 cents)
    .venv/bin/python trace_pairs.py Haloperidol Azithromycin --no-explain
    .venv/bin/python trace_pairs.py --hard                              the 40 hard pairs, not explained

Start Phoenix first (poc/phoenix.sh). It stores what it receives, so use made-up test lists only,
never a real person's medicines.
"""

import sys
import urllib.request

import local_env  # noqa: F401  loads api/.env first; the modules below read settings on import
import explain
import ingredients
import interactions
import tracing


def trace(names: list[str], explained: bool) -> None:
    with tracing.step(" + ".join(names)) as root:
        root.note(input=names)
        with tracing.step("names to ingredients (RxNorm)") as step:
            checked = ingredients.check(names)
            found = checked["ingredients"]
            step.note(input=names, output=found, shared_ingredients=checked["duplicates"], not_checked=checked["not_checked"])
        meds = [{"name": n, "ingredients": found[n]} for n in names if found[n]]
        pairs = interactions.check(meds)
        root.note(output=[{"pair": p["medicines"], "route": p["route"] or "nothing found"} for p in pairs])
        for p in pairs:
            print(f"  {' + '.join(p['medicines']):40} {p['route'] or 'nothing found'}")
        if explained:
            explain.explain(meds, pairs)


def main() -> int:
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--hard" in sys.argv:
        from eval_hard_pairs import PAIRS
        lists = [list(p[:2]) for p in PAIRS]
    elif len(names) >= 2:
        lists = [names]
    else:
        print(__doc__)
        return 1
    try:
        urllib.request.urlopen("http://127.0.0.1:6006/healthz", timeout=3)
    except OSError as e:
        print(f"Phoenix does not answer: {e}. Start it with ./phoenix.sh in poc/.")
        return 1
    interactions.DEEP_SEARCH = interactions.AGENT = True
    tracing.start()
    for names in lists:
        trace(names, "--no-explain" not in sys.argv and "--hard" not in sys.argv)
    tracing.finish()
    print("Open http://localhost:6006, project", tracing.PROJECT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
