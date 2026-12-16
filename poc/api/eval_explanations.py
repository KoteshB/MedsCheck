"""P4 eval: grounded explanations, plus the code checks that guard them (docs/evals.md).

Part 1, offline (free): feeds hand-made model answers to the verifier. A fabricated quote, a
source from another pair, an unknown pair, banned wording, a severity no quote uses and a
refusal must all be caught.

Part 2, live (costs money, needs Anthropic credentials): runs the P3 pairs through the model
and reports how many known pairs get a verified finding, how many claims the verifier dropped,
and the tokens used. Pairs with no passages are never sent to the model.

Run from poc/api:
    .venv/bin/python eval_explanations.py --offline     # part 1 only
    .venv/bin/python eval_explanations.py               # both parts; -v prints explanations
    .venv/bin/python eval_explanations.py --hard FILE   # the hard pairs, from a file saved by
                                                        # eval_hard_pairs.py --save
Calls NLM, openFDA and Anthropic with synthetic generic names, never patient data.
"""

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import local_env  # noqa: F401  loads api/.env first; the modules below read settings on import
import explain
import ingredients
import interactions
from eval_interactions import KNOWN, NONE_EXPECTED

# ---------- part 1: verifier checks ----------

PASSAGE = {"title": "Warfarin Sodium (warfarin) drug label", "url": "https://example.test/w", "updated": "20260101",
           "section": "Drug Interactions", "match": "named", "term": "aspirin", "mentions": "aspirin",
           "text": "Coadministration of warfarin and aspirin increases the risk of serious bleeding. Monitor closely if INR > 4."}
OTHER = {**PASSAGE, "url": "https://example.test/o", "text": "Take with food to reduce stomach upset."}
PAIRS = [{"medicines": ["Warfarin", "Aspirin"], "passages": [PASSAGE]},
         {"medicines": ["Metformin", "Losartan"], "passages": [OTHER]}]
MEDS = [{"name": n, "ingredients": [{"name": n.lower(), "rxcui": "0"}]} for n in ("Warfarin", "Aspirin", "Metformin", "Losartan")]
GOOD_QUOTE = "increases the risk of serious bleeding"


# One passage from each label about the same risk; neither names the other medicine (D20).
QT_A = {**PASSAGE, "url": "https://example.test/a", "title": "A label", "match": "shared risk", "risk": "QT prolongation", "label_of": "haloperidol",
        "term": "QT", "mentions": "azithromycin", "text": "Avoid use with other drugs that prolong the QT interval."}
QT_B = {**QT_A, "url": "https://example.test/b", "title": "B label", "label_of": "azithromycin", "mentions": "haloperidol",
        "text": "Cases of QT prolongation have been reported with azithromycin."}
BLEED_B = {**QT_B, "url": "https://example.test/c", "risk": "bleeding", "text": "Bleeding events have been reported with azithromycin."}
SHARED = [{"medicines": ["Haloperidol", "Azithromycin"], "passages": [QT_A, QT_B, BLEED_B]}]


def finding(**over):
    f = {"pair_id": "P1", "explanation": "Taking these together can raise the chance of bleeding.",
         "source_stated_severity": "", "questions_for_provider": ["How can I spot bleeding early?"],
         "evidence": [{"source_id": "S1", "quote": GOOD_QUOTE}]}
    f.update(over)
    return {"findings": [f], "unable_to_answer": []}


OFFLINE = [
    ("valid finding is kept", finding(), "finding"),
    ("quote with extra spaces still matches", finding(evidence=[{"source_id": "S1", "quote": "increases  the risk of\nserious bleeding"}]), "finding"),
    ("fabricated quote is dropped", finding(evidence=[{"source_id": "S1", "quote": "can cause fatal kidney failure"}]), "unable"),
    ("source from another pair is dropped", finding(evidence=[{"source_id": "S2", "quote": "Take with food to reduce stomach upset"}]), "unable"),
    ("unknown source id is dropped", finding(evidence=[{"source_id": "S9", "quote": GOOD_QUOTE}]), "unable"),
    ("too-short quote is dropped", finding(evidence=[{"source_id": "S1", "quote": "aspirin"}]), "unable"),
    ("no evidence is dropped", finding(evidence=[]), "unable"),
    ("'safe' in the explanation is dropped", finding(explanation="These are safe together if monitored."), "unable"),
    ("'you should' in the explanation is dropped", finding(explanation="You should stop taking aspirin."), "unable"),
    ("refusal becomes unable", None, "unable"),
    ("quote copied with HTML escapes still matches", finding(evidence=[{"source_id": "S1", "quote": "Monitor closely if INR &gt; 4."}]), "finding"),
]


def offline() -> int:
    _, sources, pair_ids = explain.build_request(MEDS, PAIRS)
    failures = 0
    for name, answer, expected in OFFLINE:
        results, _ = explain.verify(answer, sources, pair_ids)
        got = next(r for r in results if r["pair_id"] == "P1")["status"]
        ok = got == expected
        failures += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name:42} -> {got}")

    # Checks that look at more than the status.
    checks = []
    r, _ = explain.verify(finding(questions_for_provider=["Is it safe to take both?", "How do I spot bleeding?"]), sources, pair_ids)
    checks.append(("a question saying 'safe' is removed, the finding kept", r[0]["status"] == "finding" and r[0]["questions"] == ["How do I spot bleeding?"]))
    r, _ = explain.verify(finding(source_stated_severity="fatal"), sources, pair_ids)
    checks.append(("a severity no quote uses is blanked", r[0]["severity"] == ""))
    r, _ = explain.verify(finding(source_stated_severity="serious"), sources, pair_ids)
    checks.append(("a severity the quote uses is kept", r[0]["severity"] == "serious"))
    r, dropped = explain.verify({"findings": [{**finding()["findings"][0], "pair_id": "P7"}], "unable_to_answer": []}, sources, pair_ids)
    checks.append(("a pair we never sent is ignored", dropped == 1 and all(x["status"] != "finding" for x in r)))
    r, _ = explain.verify(finding(), sources, pair_ids)
    checks.append(("title and link come from our record", r[0]["evidence"][0]["url"] == PASSAGE["url"]))
    checks.append(("a pair with no finding says no risk described", r[1]["status"] == "no_risk_described"))
    for name, ok in checks:
        failures += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")

    _, shared_sources, shared_ids = explain.build_request(MEDS, SHARED)
    a, b, c = ({"source_id": f"S{i}", "quote": p["text"][:40]} for i, p in enumerate((QT_A, QT_B, BLEED_B), 1))
    for name, evidence, expected in (("a shared risk quoted from both labels is kept", [a, b], "finding"),
                                     ("a shared risk quoted from one label is dropped", [a], "unable"),
                                     ("two labels about different risks are dropped", [a, c], "unable"),
                                     ("a shared risk with one invented quote is dropped", [a, {**b, "quote": "azithromycin is fatal with haloperidol"}], "unable")):
        r, _ = explain.verify(finding(evidence=evidence), shared_sources, shared_ids)
        checks.append((name, r[0]["status"] == expected))
        print(f"  {'PASS' if checks[-1][1] else 'FAIL'}  {name}")
        failures += not checks[-1][1]
    total = len(OFFLINE) + len(checks)
    print(f"\nVerifier checks: {total - failures}/{total} passed.")
    return failures


# ---------- part 2: live model ----------

# List prices in USD per million tokens (input, output), as of 2026-11. Other models: no cost shown.
PRICES = {
    "claude-opus-5-5": (4, 20),
    "claude-sonnet-5-5": (2, 10),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8, 40),
}

def live(verbose: bool) -> int:
    pairs_in = [(a, b, True) for a, b in KNOWN] + [(a, b, False) for a, b in NONE_EXPECTED]
    found = known_with_finding = dropped = sent = 0
    tokens_in = tokens_out = 0
    for a, b, known in pairs_in:
        res = ingredients.check([a, b])
        meds = [{"name": n, "ingredients": res["ingredients"][n]} for n in (a, b) if res["ingredients"][n]]
        pairs = interactions.check(meds)
        out = explain.explain(meds, pairs)
        if out["usage"]:
            sent += 1
            tokens_in += out["usage"]["input_tokens"]
            tokens_out += out["usage"]["output_tokens"]
        dropped += out["dropped"]
        status = out["pairs"][0]["status"] if out["pairs"] else "not sent (no passages)"
        if status == "finding":
            found += 1
            known_with_finding += known
        tag = "known" if known else "none expected"
        print(f"  {a + ' + ' + b:38} {tag:14} {status}")
        if verbose and status == "finding":
            r = out["pairs"][0]
            print(f"      {r['explanation']}")
            for e in r["evidence"]:
                print(f"      > \"{e['quote']}\" ({e['section']}, {e['title']})")
            for q in r["questions"]:
                print(f"      ? {q}")
    print(f"\nModel: {explain.MODEL}, effort: {explain.EFFORT}.")
    print(f"Known pairs with a verified finding: {known_with_finding}/{len(KNOWN)}.")
    print(f"No-interaction pairs with a finding: {found - known_with_finding}/{len(NONE_EXPECTED)}.")
    print(f"Claims dropped by the verifier: {dropped}.")
    price = PRICES.get(explain.MODEL)
    cost = f" (about ${tokens_in / 1e6 * price[0] + tokens_out / 1e6 * price[1]:.2f})" if price else ""
    print(f"Model calls: {sent}. Tokens: {tokens_in} in, {tokens_out} out{cost}.")
    return 0


def hard(path: str) -> int:
    """Explain the hard pairs from a saved run of eval_hard_pairs.py (--save). Does the right risk
    reach the page, in a finding whose quotes were verified?"""
    from eval_hard_pairs import PAIRS
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)["pairs"]
    words = {(a, b): w for a, b, _, _, w in PAIRS}

    def one(row):
        meds = [{"name": n, "ingredients": ingredients.lookup(n) or []} for n in row["pair"]]
        try:
            return explain.explain(meds, [{"medicines": row["pair"], "passages": row["passages"]}])
        except explain.ModelUnavailable as e:
            return {"pairs": [{"status": "FAILED", "reason": str(e)}], "dropped": 0, "usage": None}

    with ThreadPoolExecutor(max_workers=4) as pool:
        outs = list(pool.map(one, rows))
    good = spent = 0
    for row, out in zip(rows, outs):
        r = row["explained"] = out["pairs"][0] if out["pairs"] else {"status": "not sent (no passages)"}
        quoted = " ".join(e["quote"] for e in r.get("evidence", []))
        hit = bool(re.search(words[tuple(row["pair"])], quoted + " " + r.get("explanation", ""), re.I))
        right = r["status"] != "finding" if row["kind"] == "unsupported" else r["status"] == "finding" and hit
        good += right
        if out["usage"]:
            price = PRICES.get(explain.MODEL, (0, 0))
            spent += (out["usage"]["input_tokens"] * price[0] + out["usage"]["output_tokens"] * price[1]) / 1e6
        print(f"  {'ok  ' if right else 'MISS'} {' + '.join(row['pair']):38} {row['match']:11} {r['status']}"
              f"{'' if r['status'] != 'finding' or hit else ', but not the expected risk'}")
        if "-v" in sys.argv and r["status"] == "finding":
            print(f"         {r['explanation']}")
            for e in r["evidence"]:
                print(f"         > \"{e['quote']}\" ({e['section']}, {e['title']})")
    print(f"\nRight risk explained, with verified quotes: {good}/{len(rows)} (the control counts as right when it has no finding).")
    print(f"Claims dropped by the verifier: {sum(o['dropped'] for o in outs)}. Cost: about ${spent:.2f}.")
    if "--save" in sys.argv:
        with open(sys.argv[sys.argv.index("--save") + 1], "w", encoding="utf-8") as f:
            json.dump({"pairs": rows}, f, indent=1, ensure_ascii=False)
    return 0


def main() -> int:
    if "--hard" in sys.argv:
        return hard(sys.argv[sys.argv.index("--hard") + 1])
    print("Part 1: verifier checks (offline)")
    failures = offline()
    if "--offline" in sys.argv:
        return 1 if failures else 0
    print("\nPart 2: live model")
    try:
        live("-v" in sys.argv)
    except explain.ModelUnavailable as e:
        print(f"  The model call failed: {e}")
        return 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
