"""Print exactly what would be sent to the model for a medicine list, without sending it.

    .venv/bin/python show_request.py Coumadin Advil Tylenol
    .venv/bin/python show_request.py --no-system Coumadin Advil

Runs the same steps as POST /api/evaluate: the RxNorm lookup (NLM), the openFDA
label passages, then explain.build_request(). It stops before the model call, so
it never contacts Anthropic and costs nothing. Names go to NLM and openFDA, as
they do on the website. Nothing is saved.
"""

import argparse
import sys

import local_env  # noqa: F401  (loads api/.env, for MEDSCHECK_MODEL and MEDSCHECK_EFFORT)

import explain
import ingredients
import interactions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="+", help="2 to 15 medicine names")
    parser.add_argument("--no-system", action="store_true", help="don't print the system prompt")
    args = parser.parse_args()

    names = [n.strip() for n in args.names if n.strip()]
    if not 2 <= len(names) <= 15:
        parser.error("give 2 to 15 medicine names")
    if len({n.lower() for n in names}) != len(names):
        parser.error("each medicine name must be different")

    try:
        res = ingredients.check(names)
        meds = [{"name": n, "ingredients": res["ingredients"][n]} for n in names if res["ingredients"][n]]
        pairs = interactions.check(meds)
    except ingredients.SourceUnavailable as e:
        print(f"A drug data service didn't answer: {e}", file=sys.stderr)
        return 1

    msg, _sources, pair_ids = explain.build_request(meds, pairs)

    print("Settings")
    print(f"  model:      {explain.MODEL}")
    print(f"  effort:     {explain.EFFORT}")
    print(f"  max_tokens: {explain.MAX_TOKENS}")
    print("  format:     JSON schema (explain.SCHEMA)")
    if res["not_checked"]:
        print(f"Not found in RxNorm, so not sent: {', '.join(res['not_checked'])}")
    if res["duplicates"]:
        dups = "; ".join(f"{d['ingredient']['name']} in {', '.join(d['medicines'])}" for d in res["duplicates"])
        print(f"Shared ingredients (found by code, not sent as pairs): {dups}")

    if not pair_ids:
        print("\nNo pair has label passages, so the website makes no model call for this list.")
        print("This is the message it would have built:\n")
    else:
        print(f"\nPairs sent: {', '.join(pair_ids)}")
        print(f"Size: system prompt {len(explain.SYSTEM_PROMPT)} characters, user message {len(msg)} characters\n")

    if not args.no_system:
        print("==== system prompt ====")
        print(explain.SYSTEM_PROMPT)
        print()
    print("==== user message ====")
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
