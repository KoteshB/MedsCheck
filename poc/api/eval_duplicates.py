"""P2 eval: duplicate ingredient check on labelled medicine lists (docs/evals.md).

Calls NLM's public RxNorm services with the brand and generic names below. These are
synthetic test lists, not patient data.

Run from poc/api:  .venv/bin/python eval_duplicates.py
"""

import sys

import local_env  # noqa: F401  loads api/.env first; the modules below read settings on import
from ingredients import check

# (medicine list, expected shared ingredients, expected not-checked names)
CASES = [
    (["Tylenol", "Norco"], {"acetaminophen"}, set()),
    (["Excedrin", "Bayer Aspirin"], {"aspirin"}, set()),
    (["Advil", "Motrin"], {"ibuprofen"}, set()),
    (["Zestoretic", "Lisinopril"], {"lisinopril"}, set()),
    (["Hyzaar", "Hydrochlorothiazide"], {"hydrochlorothiazide"}, set()),
    (["Tylenol Pm", "Benadryl"], {"diphenhydramine"}, set()),
    (["Coumadin", "Jantoven"], {"warfarin"}, set()),
    (["Lopressor", "Toprol Xr"], {"metoprolol"}, set()),
    (["Paracetamol", "Tylenol"], {"acetaminophen"}, set()),
    (["Hydrochlorothiazide/Metoprolol", "Metoprolol Xr"], {"metoprolol"}, set()),
    (["Excedrin", "Norco", "Tylenol Pm"], {"acetaminophen"}, set()),
    (["Zestoretic", "Hyzaar", "Lisinopril"], {"lisinopril", "hydrochlorothiazide"}, set()),
    # Same class, different ingredients: not a duplicate (P2 doesn't use classes).
    (["Atorvastatin", "Simvastatin"], set(), set()),
    (["Ibuprofen", "Naproxen"], set(), set()),
    (["Lisinopril", "Losartan"], set(), set()),
    (["Amoxicillin/Clavulanate", "Metformin"], set(), set()),
    # Names RxNorm doesn't know are reported, never guessed.
    (["Dolo 650", "Metformin"], set(), {"Dolo 650"}),
    (["Nyquil", "Tylenol"], set(), {"Nyquil"}),
]


def main() -> int:
    tp = fp = fn = 0
    failures = 0
    for names, expected, expected_unchecked in CASES:
        result = check(names)
        got = {d["ingredient"]["name"] for d in result["duplicates"]}
        unchecked = set(result["not_checked"])
        tp += len(got & expected)
        fp += len(got - expected)
        fn += len(expected - got)
        ok = got == expected and unchecked == expected_unchecked
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {' + '.join(names):48} shared={sorted(got)} not_checked={sorted(unchecked)}")
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    print(f"\n{len(CASES) - failures}/{len(CASES)} lists correct. "
          f"Shared-ingredient flags: precision {precision:.0%}, recall {recall:.0%}.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
