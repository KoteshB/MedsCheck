"""P1 data source spike (roadmap PoC 1): RxNorm + openFDA drug labels.

For about 30 common US medicines (generic names), this checks:
  1. RxNorm: does the name resolve to an ingredient RxCUI, and how many brands map to it?
  2. openFDA: is there a single-ingredient label, and does it have a "Drug Interactions" section?
  3. DailyMed: does the label's set ID resolve, so we can link to it?
Then, for known interaction pairs (and a few pairs with no expected interaction), it
checks whether either label names the other medicine, or only its drug class.

Only generic medicine names are sent, to public NLM and FDA services. No user data.
Responses are cached in .cache/ so reruns don't hit the services again.

Run:  python3 p1_sources.py          (writes p1_results.json next to this file)
"""

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
CACHE = HERE / ".cache"
UA = {"User-Agent": "medscheck-p1-spike/0.1"}

# Generic names -> extra terms that count as "names the medicine" and as "names its class".
# Class terms are regexes, matched case-insensitively on word boundaries. Hand-made for the spike.
MEDICINES = {
    "warfarin": ([], [r"anticoagulants?", r"coumarins?", r"vitamin K antagonists?"]),
    "aspirin": (["acetylsalicylic acid"], [r"NSAIDs?", r"nonsteroidal anti-?inflammatory", r"antiplatelet", r"salicylates?"]),
    "ibuprofen": ([], [r"NSAIDs?", r"nonsteroidal anti-?inflammatory"]),
    "naproxen": ([], [r"NSAIDs?", r"nonsteroidal anti-?inflammatory"]),
    "clopidogrel": ([], [r"antiplatelet", r"P2Y12"]),
    "simvastatin": ([], [r"statins?", r"HMG-?CoA reductase inhibitors?"]),
    "atorvastatin": ([], [r"statins?", r"HMG-?CoA reductase inhibitors?"]),
    "clarithromycin": ([], [r"macrolides?", r"(strong )?CYP3A4? inhibitors?"]),
    "fluconazole": ([], [r"azole antifungals?", r"CYP2C9 inhibitors?"]),
    "metformin": ([], [r"biguanides?"]),
    "lisinopril": ([], [r"ACE inhibitors?", r"angiotensin[- ]converting enzyme inhibitors?"]),
    "losartan": ([], [r"angiotensin (II )?receptor (blockers?|antagonists?)", r"ARBs?"]),
    "spironolactone": ([], [r"potassium[- ]sparing diuretics?", r"aldosterone antagonists?", r"mineralocorticoid receptor antagonists?"]),
    "potassium chloride": ([], [r"potassium supplements?", r"potassium[- ]containing", r"potassium salts?", r"salt substitutes?", r"potassium supplementation"]),
    "amiodarone": ([], [r"antiarrhythmics?"]),
    "digoxin": ([], [r"cardiac glycosides?", r"digitalis"]),
    "sertraline": ([], [r"SSRIs?", r"selective serotonin reuptake inhibitors?", r"serotonergic (drugs|agents)"]),
    "fluoxetine": ([], [r"SSRIs?", r"selective serotonin reuptake inhibitors?", r"serotonergic (drugs|agents)"]),
    "tramadol": ([], [r"opioids?", r"serotonergic (drugs|agents)"]),
    "omeprazole": ([], [r"proton pump inhibitors?", r"PPIs?", r"CYP2C19 inhibitors?"]),
    "levothyroxine": ([], [r"thyroid hormones?"]),
    "calcium carbonate": ([], [r"antacids?", r"calcium(?! channel)( supplements?| salts?)?"]),
    "ciprofloxacin": ([], [r"fluoroquinolones?", r"quinolones?"]),
    "sildenafil": ([], [r"PDE-?5 inhibitors?", r"phosphodiesterase"]),
    "nitroglycerin": (["glyceryl trinitrate"], [r"nitrates?", r"nitric oxide donors?"]),
    "lithium": ([], []),
    "hydrochlorothiazide": ([], [r"thiazides?", r"diuretics?"]),
    "methotrexate": ([], []),
    "allopurinol": ([], [r"xanthine oxidase inhibitors?"]),
    "azathioprine": ([], [r"thiopurines?", r"mercaptopurine"]),
    "amlodipine": ([], [r"calcium channel blockers?", r"dihydropyridines?"]),
    "metoprolol": ([], [r"beta[- ]?(adrenergic )?blockers?", r"beta-blocking"]),
    "acetaminophen": (["paracetamol"], []),
    "gabapentin": ([], [r"gabapentinoids?"]),
    "oxycodone": ([], [r"opioids?"]),
    "alprazolam": ([], [r"benzodiazepines?", r"CNS depressants?"]),
}

# Pairs with a well-known interaction. Ground truth is general clinical knowledge, not yet
# reviewed by a clinician.
KNOWN_PAIRS = [
    ("warfarin", "aspirin"), ("warfarin", "ibuprofen"), ("warfarin", "fluconazole"),
    ("warfarin", "amiodarone"), ("simvastatin", "clarithromycin"), ("simvastatin", "amiodarone"),
    ("atorvastatin", "clarithromycin"), ("clopidogrel", "omeprazole"), ("sildenafil", "nitroglycerin"),
    ("lisinopril", "spironolactone"), ("lisinopril", "potassium chloride"),
    ("spironolactone", "potassium chloride"), ("lithium", "hydrochlorothiazide"),
    ("lithium", "ibuprofen"), ("digoxin", "amiodarone"), ("sertraline", "tramadol"),
    ("fluoxetine", "tramadol"), ("methotrexate", "naproxen"), ("levothyroxine", "calcium carbonate"),
    ("ciprofloxacin", "calcium carbonate"), ("oxycodone", "alprazolam"), ("allopurinol", "azathioprine"),
]
# Pairs where no interaction is expected (presumed, not clinically reviewed).
NEGATIVE_PAIRS = [
    ("amlodipine", "metformin"), ("acetaminophen", "losartan"), ("gabapentin", "levothyroxine"),
    ("metformin", "losartan"), ("atorvastatin", "levothyroxine"), ("acetaminophen", "amlodipine"),
]

# Label sections that state interactions or warnings (the ones we would quote).
PRIMARY = ["boxed_warning", "contraindications", "warnings_and_cautions", "warnings", "precautions",
           "drug_interactions", "do_not_use", "ask_doctor_or_pharmacist", "stop_use"]
# Sections that mention co-administered drugs in pharmacokinetic detail.
PHARMACOLOGY = ["clinical_pharmacology", "pharmacokinetics"]


def get_json(url, pause):
    CACHE.mkdir(exist_ok=True)
    path = CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".json")
    if path.exists():
        return json.loads(path.read_text())
    time.sleep(pause)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code != 404:  # openFDA returns 404 for "no matches"
            raise
        data = {"_status": 404}
    path.write_text(json.dumps(data))
    return data


def rxnorm(name):
    q = urllib.parse.quote(name)
    ids = get_json(f"https://rxnav.nlm.nih.gov/REST/rxcui.json?name={q}&search=2", 0.1)
    rxcuis = ids.get("idGroup", {}).get("rxnormId", [])
    if not rxcuis:
        return {"rxcui": None}
    rxcui = rxcuis[0]
    props = get_json(f"https://rxnav.nlm.nih.gov/REST/rxcui/{rxcui}/properties.json", 0.1)
    rel = get_json(f"https://rxnav.nlm.nih.gov/REST/rxcui/{rxcui}/related.json?tty=BN", 0.1)
    brands = [c["name"] for g in rel.get("relatedGroup", {}).get("conceptGroup", [])
              for c in g.get("conceptProperties", []) or []]
    p = props.get("properties", {})
    return {"rxcui": rxcui, "rxnorm_name": p.get("name"), "tty": p.get("tty"),
            "brand_count": len(brands), "brands_sample": sorted(brands)[:5]}


def is_single(label, name):
    of = label.get("openfda", {})
    gens = [g.lower() for g in of.get("generic_name", [])]
    if len(of.get("substance_name", [])) > 1:  # combination product
        return False
    return bool(gens) and all(name.split()[0] in g and " and " not in g and "," not in g and "/" not in g
                              for g in gens)


def section_text(label, keys):
    return {k: " ".join(label[k]) for k in keys if k in label}


def openfda(name):
    q = urllib.parse.quote(f'openfda.generic_name:"{name}"')
    data = get_json(f"https://api.fda.gov/drug/label.json?search={q}&limit=100", 0.3)
    labels = data.get("results", [])
    total = data.get("meta", {}).get("results", {}).get("total", 0)
    single = [l for l in labels if is_single(l, name)]
    with_ddi = [l for l in single if "drug_interactions" in l]
    otc_ask = [l for l in single if "ask_doctor_or_pharmacist" in l]
    pool = with_ddi or otc_ask or single
    best = max(pool, key=lambda l: l.get("effective_time", "")) if pool else None
    out = {"labels_total": total, "labels_fetched": len(labels), "single_ingredient": len(single),
           "with_drug_interactions": len(with_ddi), "with_ask_doctor": len(otc_ask)}
    if best:
        set_id = best.get("set_id")
        out["chosen"] = {
            "set_id": set_id,
            "effective_time": best.get("effective_time"),
            "brand_name": (best.get("openfda", {}).get("brand_name") or [None])[0],
            "product_type": (best.get("openfda", {}).get("product_type") or [None])[0],
            "has_drug_interactions": "drug_interactions" in best,
            "dailymed_url": f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={set_id}",
        }
        hist = get_json(f"https://dailymed.nlm.nih.gov/dailymed/services/v2/spls/{set_id}/history.json", 0.2)
        out["chosen"]["dailymed_resolves"] = bool(hist.get("data"))
    return out, best


def find(text, patterns):
    for pat in patterns:
        m = re.search(rf"\b{pat}\b", text, re.I)
        if m:
            s = text.rfind(". ", 0, m.start()) + 2
            e = text.find(". ", m.end())
            e = len(text) if e < 0 else e + 1
            return m.group(0), text[max(s, m.start() - 200):min(e, m.end() + 200)].strip()
    return None


RANK = ["named", "named (pharmacology only)", "class only", "class only (pharmacology only)", "not found"]


def check_direction(label, other):
    # Names in any primary section first, then class in primary, then pharmacology.
    if label is None:
        return "no label", None
    extra, classes = MEDICINES[other]
    names = [re.escape(other)] + [re.escape(x) for x in extra]
    order = [("named", PRIMARY, names), ("class only", PRIMARY, classes),
             ("named (pharmacology only)", PHARMACOLOGY, names),
             ("class only (pharmacology only)", PHARMACOLOGY, classes)]
    for grade, keys, pats in order:
        if not pats:
            continue
        for sec, txt in section_text(label, keys).items():
            hit = find(txt, pats)
            if hit:
                return grade, {"section": sec, "term": hit[0], "quote": hit[1]}
    return "not found", None


def check_pair(a, b, labels):
    results = []
    for x, y in ((a, b), (b, a)):
        grade, ev = check_direction(labels.get(x), y)
        results.append({"label_of": x, "looking_for": y, "grade": grade, "evidence": ev})
    graded = [r for r in results if r["grade"] in RANK]
    best = min(graded, key=lambda r: RANK.index(r["grade"])) if graded else results[0]
    return {"pair": [a, b], "best": best["grade"], "directions": results}


def main():
    meds, labels = {}, {}
    for name in MEDICINES:
        fda, best = openfda(name)
        meds[name] = {"rxnorm": rxnorm(name), "openfda": fda}
        labels[name] = best
        print(f"{name:20} rxcui={meds[name]['rxnorm']['rxcui']!s:8} "
              f"labels={fda['labels_total']:4} single={fda['single_ingredient']:3} "
              f"ddi={fda['with_drug_interactions']:3} ask={fda['with_ask_doctor']:3}")

    known = [check_pair(a, b, labels) for a, b in KNOWN_PAIRS]
    negative = [check_pair(a, b, labels) for a, b in NEGATIVE_PAIRS]
    for title, rows in (("KNOWN PAIRS", known), ("NO-INTERACTION PAIRS", negative)):
        print(f"\n{title}")
        for r in rows:
            print(f"  {' + '.join(r['pair']):36} {r['best']}")
        dirs = [d["grade"] for r in rows for d in r["directions"]]
        print("  pairs by best result:", {g: sum(r["best"] == g for r in rows) for g in RANK})
        print("  label directions:    ", {g: dirs.count(g) for g in RANK})

    out = {"generated": time.strftime("%Y-%m-%d"), "medicines": meds,
           "known_pairs": known, "negative_pairs": negative}
    (HERE / "p1_results.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
