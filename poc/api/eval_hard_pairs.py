"""Hard-pairs eval: is the right risk retrieved, not only any passage? (docs/evals.md)

40 pairs from common interaction types. Each has the risk a correct answer must mention and a
kind that says how the pair can be found:

    named         one label names the other medicine
    class         one label names the other medicine's drug class
    one-label     some labels of the drug name the other medicine, but not the one we read
    selection     no usable label was selected, or the label uses another name (iron)
    shared-risk   each label warns about the same risk, and neither names the other medicine
    group         a label warns about a group ("other CNS depressants") that includes the other
    unsupported   US labels do not support an answer, so finding nothing is correct (control)

Each pair gets one of three grades:

    right risk    a returned passage states the expected risk next to the matched words
    other         passages were returned, but none states the expected risk there
    nothing       no passage was returned

The risk check is a word search on the passages the model would see, so it can be fooled: read
the passages with -v when a grade changes.

How the answers were set (2026-12-15): 39 pairs are rated Major or Moderate in DDInter 2.0, a
public interaction database, and the control is rated Unknown. No clinician has reviewed them.
Two rules:
  - Citalopram + ondansetron passes only on QT prolongation. Serotonin syndrome is also a real
    risk there, but counting it would hide that the heart rhythm risk was missed.
  - Labels of combination products are not evidence for one of their ingredients, because the
    warning may come from the other one. So the dextromethorphan + quinidine label, which names
    fluoxetine, does not count. Since D23, fluoxetine + dextromethorphan is found through
    single-ingredient labels of other medicines instead.

Calls NLM and openFDA with these synthetic generic names. Run from poc/api:
    .venv/bin/python eval_hard_pairs.py                 (add -v to print the passages)
    .venv/bin/python eval_hard_pairs.py --save FILE     (also write the results as JSON)
The search of all labels (D19) and the agents (D20) run as in the API: on by default (D24).
MEDSCHECK_AGENT=0 or MEDSCHECK_DEEP_SEARCH=0 measures without them; --deep and --agent still
turn them on when the environment turns them off.
"""

import json
import re
import sys
from collections import Counter

import local_env  # noqa: F401  loads api/.env first; the modules below read settings on import
import ingredients
import interactions

# Words that show a passage is about a risk. [^.] keeps a match inside one sentence.
QT = r"\bQT|torsade"
SEROTONIN = r"serotonin syndrome"
SEDATION = r"(CNS|central nervous system)[- ]depress|sedati|drows|somnol|respiratory depression"
POTASSIUM = r"hyperkal|(increas|elevat|rais)\w*( in)?( serum)? potassium"
MUSCLE = r"myopathy|rhabdomyolysis"
LEVEL_UP = (r"(increas|elevat|rais|higher)\w*[^.]{0,80}(exposure|concentration|level|AUC|effect|toxicit)"
            r"|(exposure|concentration|level|AUC)\w*[^.]{0,60}(increas|elevat)"
            r"|(decreas|reduc)\w*[^.]{0,20}clearance|clearance[^.]{0,40}(decreas|reduc)")
LEVEL_DOWN = (r"(decreas|reduc|lower)\w*[^.]{0,80}(exposure|concentration|level|AUC|effect|efficacy)"
              r"|(exposure|concentration|level|efficacy)\w*[^.]{0,80}(decreas|reduc|lower)|less effective")
LITHIUM = r"lithium toxicity|serum lithium"
SUGAR = r"hypoglyc"
CONTRACEPTION = r"contracepti"
PRESSURE = r"hypotensi|blood pressure"
ABSORPTION = r"absor(b|ption)|chelat"
STOMACH = r"bleed|ulcer|gastrointestinal side effects"

# (medicine, medicine, kind, the risk a correct answer must mention, words for that risk)
PAIRS = [
    ("Citalopram", "Ondansetron", "class", "QT prolongation", QT),
    ("Haloperidol", "Azithromycin", "shared-risk", "QT prolongation", QT),
    ("Methadone", "Ciprofloxacin", "shared-risk", "QT prolongation", QT),
    ("Escitalopram", "Hydroxychloroquine", "shared-risk", "QT prolongation", QT),
    ("Sertraline", "Sumatriptan", "class", "serotonin syndrome", SEROTONIN),
    ("Duloxetine", "Sumatriptan", "class", "serotonin syndrome", SEROTONIN),
    ("Fluoxetine", "Dextromethorphan", "group", "serotonin syndrome", SEROTONIN),
    ("Venlafaxine", "Tramadol", "named", "serotonin syndrome", SEROTONIN),
    ("Mirtazapine", "Tramadol", "named", "serotonin syndrome", SEROTONIN),
    ("Amitriptyline", "Tramadol", "named", "serotonin syndrome", SEROTONIN),
    ("Zolpidem", "Diphenhydramine", "group", "added sedation", SEDATION),
    ("Lorazepam", "Diphenhydramine", "class", "added sedation", SEDATION),
    ("Gabapentin", "Hydroxyzine", "selection", "added sedation", SEDATION),
    ("Quetiapine", "Clarithromycin", "named", "higher quetiapine level", LEVEL_UP),
    ("Buspirone", "Diltiazem", "named", "higher buspirone level", LEVEL_UP),
    ("Alprazolam", "Erythromycin", "named", "higher alprazolam level", LEVEL_UP),
    ("Oxycodone", "Fluconazole", "class", "higher oxycodone level", LEVEL_UP),
    ("Tacrolimus", "Fluconazole", "named", "higher tacrolimus level", LEVEL_UP),
    ("Atorvastatin", "Diltiazem", "named", "muscle damage", MUSCLE),
    ("Simvastatin", "Diltiazem", "named", "muscle damage", MUSCLE),
    ("Apixaban", "Carbamazepine", "named", "lower apixaban level", LEVEL_DOWN),
    ("Rivaroxaban", "Phenytoin", "named", "lower rivaroxaban level", LEVEL_DOWN),
    ("Tamoxifen", "Paroxetine", "named", "tamoxifen works less well", LEVEL_DOWN),
    ("Codeine", "Paroxetine", "named", "less pain relief from codeine", r"reduced (analgesic )?efficacy|opioid withdrawal"),
    ("Metoprolol", "Diphenhydramine", "one-label", "higher metoprolol level", LEVEL_UP),
    ("Clozapine", "Fluvoxamine", "named", "higher clozapine level", LEVEL_UP),
    ("Theophylline", "Fluvoxamine", "named", "higher theophylline level", LEVEL_UP),
    ("Lithium", "Losartan", "named", "lithium toxicity", LITHIUM),
    ("Glipizide", "Propranolol", "one-label", "low blood sugar, or its signs hidden", SUGAR),
    ("Levonorgestrel", "Rifampin", "class", "contraceptive failure", CONTRACEPTION),
    ("Levonorgestrel", "Carbamazepine", "named", "contraceptive failure", CONTRACEPTION),
    ("Trimethoprim", "Spironolactone", "named", "high potassium", POTASSIUM),
    ("Trimethoprim", "Lisinopril", "shared-risk", "high potassium", POTASSIUM),
    ("Tadalafil", "Doxazosin", "named", "low blood pressure", PRESSURE),
    ("Ciprofloxacin", "Ferrous sulfate", "selection", "less ciprofloxacin absorbed", ABSORPTION),
    ("Levothyroxine", "Ferrous sulfate", "named", "less levothyroxine absorbed", ABSORPTION),
    ("Doxycycline", "Calcium carbonate", "class", "less doxycycline absorbed", ABSORPTION),
    ("Alendronate", "Calcium carbonate", "class", "less alendronate absorbed", ABSORPTION),
    ("Ibuprofen", "Prednisone", "class", "stomach ulcer or bleeding", STOMACH),
    ("Minoxidil", "Ibuprofen", "unsupported", "weaker blood pressure control", PRESSURE),
]


def states_risk(passage: dict, words: str) -> bool:
    """Are the risk words within two sentences of the matched medicine or class?

    Two, because interaction tables read "impact. What to do. Examples: paroxetine, ...". Label
    highlights list unrelated warnings back to back, each ending with its section number,
    such as "(5.2)". They are read one by one, so a neighbour's risk does not count.
    """
    for item in re.split(r"\(\s*\d{1,2}\.\d{1,2}\s*\)", passage["text"]):
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", item)
        matched = [i for i, s in enumerate(sentences) if passage["term"].lower() in s.lower()]
        risk = [i for i, s in enumerate(sentences) if re.search(words, s, re.I)]
        if any(abs(i - j) <= 2 for i in matched for j in risk):
            return True
    return False


def grade(passages: list[dict], words: str) -> str:
    """Passages of the investigator agent (D20) count in pairs: one from each medicine's labels,
    about the same risk, and both must state it."""
    if not passages:
        return "nothing"
    shared = [p for p in passages if p["match"] == "shared risk"]
    by_risk = {p["risk"]: {q["label_of"] for q in shared if q["risk"] == p["risk"] and re.search(words, q["text"], re.I)}
               for p in shared}
    right = (any(states_risk(p, words) for p in passages if p not in shared)
             or any(len(labels) == 2 for labels in by_risk.values()))
    return "right risk" if right else "other"


def correct(row: dict) -> bool:
    return row["grade"] == ("nothing" if row["kind"] == "unsupported" else "right risk")


def retrieve(a: str, b: str) -> dict:
    """The same two calls the API makes for a list of two medicines."""
    found = ingredients.check([a, b])["ingredients"]
    return interactions.check([{"name": n, "ingredients": found[n]} for n in (a, b)])[0]


def run(verbose: bool) -> list[dict]:
    rows = []
    for n, (a, b, kind, risk, words) in enumerate(PAIRS, 1):
        result = retrieve(a, b)
        ps = result["passages"]
        match = next((m for m in ("named", "class", "shared risk") if any(p["match"] == m for p in ps)), "nothing")
        row = {"pair": [a, b], "kind": kind, "risk": risk, "match": match, "grade": grade(ps, words),
               "route": result["route"], "passages": ps, "labels_checked": result["labels_checked"],
               "agent_runs": result["agent_runs"], "agent_failed": result["agent_failed"],
               "decisions": result["decisions"], "agent_errors": result["agent_errors"]}
        rows.append(row)
        print(f"  {'ok  ' if correct(row) else 'MISS'} {n:2} {a + ' + ' + b:36} {kind:12} {match:11} "
              f"{row['grade']:11} expects: {'nothing' if kind == 'unsupported' else risk}")
        if verbose:
            for p in ps:
                m = re.search(words, p["text"], re.I)
                start = max(0, m.start() - 120) if m else 0
                print(f"          [{p['label_of']} label, {p['section']}, {p['match']}: {p['term']}] "
                      f"{'RIGHT RISK' if states_risk(p, words) else 'other'}: {p['text'][start:start + 320]}")
    return rows


def main() -> int:
    data = interactions._get(f"{interactions.OPENFDA}?limit=1")  # labels are updated weekly
    updated = data["meta"]["last_updated"]
    print(f"Hard pairs (openFDA labels of {updated})")
    interactions.AGENT = interactions.AGENT or "--agent" in sys.argv
    interactions.DEEP_SEARCH = interactions.DEEP_SEARCH or "--deep" in sys.argv or interactions.AGENT
    print(f"Search all labels when the chosen ones say nothing: {'on' if interactions.DEEP_SEARCH else 'off'}")
    print(f"Investigator agent: {'on' if interactions.AGENT else 'off'}")
    rows = run("-v" in sys.argv)

    match = Counter(r["match"] for r in rows)
    answerable = [r for r in rows if r["kind"] != "unsupported"]
    controls = [r for r in rows if r["kind"] == "unsupported"]
    print(f"\nAny passage: {match['named']} named, {match['class']} class, {match['shared risk']} shared risk, {match['nothing']} nothing.")
    print(f"Right risk: {sum(map(correct, answerable))}/{len(answerable)} pairs that labels can answer.")
    for kind in dict.fromkeys(r["kind"] for r in answerable):
        of_kind = [r for r in answerable if r["kind"] == kind]
        print(f"    {kind:12} {sum(map(correct, of_kind))}/{len(of_kind)}")
    print(f"Controls with nothing returned: {sum(map(correct, controls))}/{len(controls)}.")

    if interactions.AGENT:
        runs = [r for row in rows for r in row["agent_runs"]]
        tokens = [sum(r[k] for r in runs) for k in ("tokens_in", "tokens_out")]
        print(f"Agent: {len(runs)} runs on {sum(bool(r['agent_runs']) for r in rows)} pairs, "
              f"{sum(bool(r['passages']) for r in runs)} found something, "
              f"{sum(r['rejected'] for r in runs)} rejected by the reviewer, {sum(r['tool_calls'] for r in runs)} tool calls, "
              f"{tokens[0]} tokens in, {tokens[1]} out, {sum(r['agent_failed'] for r in rows)} pairs failed.")

    if "--save" in sys.argv:
        with open(sys.argv[sys.argv.index("--save") + 1], "w", encoding="utf-8") as f:
            json.dump({"openfda_last_updated": updated, "pairs": rows}, f, indent=1, ensure_ascii=False)
    return 0 if all(map(correct, rows)) else 1


if __name__ == "__main__":
    sys.exit(main())
