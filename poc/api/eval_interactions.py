"""P3 eval: retrieval recall for sourced interaction lookup (docs/evals.md).

For known interaction pairs, is a label passage that mentions the other medicine retrieved?
For pairs with no expected interaction, is nothing retrieved? Pairs come from the P1 spike
(docs/research/p1-data-source-spike.md). Ground truth is general clinical knowledge, not yet
reviewed by a clinician.

Calls NLM and openFDA with these synthetic generic names. Run from poc/api:
    .venv/bin/python eval_interactions.py          (add -v to print the passages)
"""

import sys

import local_env  # noqa: F401  loads api/.env first; the modules below read settings on import
import ingredients
import interactions

KNOWN = [
    ("Warfarin", "Aspirin"), ("Warfarin", "Ibuprofen"), ("Warfarin", "Fluconazole"),
    ("Warfarin", "Amiodarone"), ("Simvastatin", "Clarithromycin"), ("Simvastatin", "Amiodarone"),
    ("Atorvastatin", "Clarithromycin"), ("Clopidogrel", "Omeprazole"), ("Sildenafil", "Nitroglycerin"),
    ("Lisinopril", "Spironolactone"), ("Lisinopril", "Potassium chloride"),
    ("Spironolactone", "Potassium chloride"), ("Lithium", "Hydrochlorothiazide"),
    ("Lithium", "Ibuprofen"), ("Digoxin", "Amiodarone"), ("Sertraline", "Tramadol"),
    ("Fluoxetine", "Tramadol"), ("Methotrexate", "Naproxen"), ("Levothyroxine", "Calcium carbonate"),
    ("Ciprofloxacin", "Calcium carbonate"), ("Oxycodone", "Alprazolam"), ("Allopurinol", "Azathioprine"),
    # Found by the P1 spike: the metformin label lists calcium channel blockers.
    ("Amlodipine", "Metformin"),
]
NONE_EXPECTED = [
    ("Acetaminophen", "Losartan"), ("Gabapentin", "Levothyroxine"), ("Metformin", "Losartan"),
    ("Atorvastatin", "Levothyroxine"), ("Acetaminophen", "Amlodipine"),
]


def run(pairs, verbose):
    rows = []
    for a, b in pairs:
        found = ingredients.check([a, b])
        meds = [{"name": n, "ingredients": found["ingredients"][n]} for n in (a, b) if found["ingredients"][n]]
        if len(meds) < 2:
            rows.append((a, b, "not in RxNorm", []))
            continue
        result = interactions.check(meds)[0]
        ps = result["passages"]
        grade = "named" if any(p["match"] == "named" for p in ps) else "class only" if ps else "nothing"
        rows.append((a, b, grade, ps))
        print(f"  {a + ' + ' + b:38} {grade:11} {len(ps)} passage(s)  labels: {', '.join(result['labels_checked'])}")
        if verbose:
            for p in ps:
                print(f"      [{p['label_of']} label, {p['section']}, {p['match']}: {p['term']}] {p['text'][:240]}")
    return rows


def main() -> int:
    verbose = "-v" in sys.argv
    interactions.AGENT = interactions.AGENT or "--agent" in sys.argv  # D20
    interactions.DEEP_SEARCH = interactions.DEEP_SEARCH or "--deep" in sys.argv or interactions.AGENT  # D19
    print("Known interaction pairs")
    known = run(KNOWN, verbose)
    print("\nPairs with no expected interaction")
    none = run(NONE_EXPECTED, verbose)

    hit = sum(r[2] in ("named", "class only") for r in known)
    named = sum(r[2] == "named" for r in known)
    clean = sum(r[2] == "nothing" for r in none)
    print(f"\nRecall: {hit}/{len(known)} known pairs have a passage ({named} name the other medicine).")
    print(f"No-interaction pairs with nothing retrieved: {clean}/{len(none)}.")
    return 0 if hit == len(known) else 1


if __name__ == "__main__":
    sys.exit(main())
