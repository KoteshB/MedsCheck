# P1 data source spike: RxNorm and openFDA drug labels

Roadmap step P1 for PoC 1 (US medicines). See [roadmap.md](../roadmap.md) and D13 in [design-decisions.md](../design-decisions.md). Run on 2026-12-13.

**Result:** RxNorm and openFDA drug labels are good enough to build PoC 1 on. Both are free for a public app. All 36 test medicines resolved, and every one of the 22 known interaction pairs has a quotable passage in at least one of the two labels. The main work they leave is choosing the right label and splitting it into clean passages (P3).

The script is [poc/spike/p1_sources.py](../../poc/spike/p1_sources.py), and its full output, with the quotes, is [poc/spike/p1_results.json](../../poc/spike/p1_results.json).

## What was tested

- **36 common US medicines** by generic name, chosen because they appear in well-known interactions.
- **22 known interaction pairs**, for example warfarin + aspirin, simvastatin + clarithromycin and sildenafil + nitroglycerin.
- **6 pairs where no interaction was expected.**
- For each medicine:
  - RxNorm: does the name resolve to an ingredient, and how many brand names map to it?
  - openFDA: is there a label for that ingredient alone, does it have a "Drug Interactions" section, and does its DailyMed link work?
- For each pair: does either label name the other medicine, or only its drug class (for example "NSAIDs")?

The pairs and the expected results come from general clinical knowledge. No clinician has reviewed them yet.

## Results

### Medicines

| Check | Result |
|---|---|
| Name resolves to an RxNorm ingredient | 36 of 36 |
| Single-ingredient openFDA label found | 36 of 36 |
| Chosen label has a "Drug Interactions" section | 33 of 36. The other 3 are over-the-counter labels (aspirin, calcium carbonate, acetaminophen), which use consumer sections such as "Ask a doctor or pharmacist" instead |
| DailyMed link resolves for the chosen label | 36 of 36 |
| Brand names per ingredient in RxNorm | 0 (lithium) to 78 (acetaminophen) |

### Known interaction pairs (22)

| Best result across the two labels | Pairs |
|---|---|
| A label names the other medicine | 20 |
| The labels name only its drug class | 2: lisinopril + potassium chloride ("potassium supplements"), ciprofloxacin + calcium carbonate ("antacids") |
| Not found | 0 |

Looking at each label separately (44 directions): 30 name the other medicine, 12 name only its class, and 2 find nothing. Both misses are the over-the-counter calcium carbonate label, which doesn't mention prescription medicines. **Checking both labels in a pair matters:** one label often names the other medicine when the other label names only a class.

Examples of passages found:

- Clopidogrel label: "CYP2C19 inhibitors: Avoid concomitant use of omeprazole or esomeprazole."
- Amiodarone label: "Limit the dose of simvastatin in patients on amiodarone to 20 mg daily."
- Nitroglycerin label: "Do not use NITROSTAT in patients who are taking PDE-5 Inhibitors, such as avanafil, sildenafil, tadalafil, vardenafil hydrochloride."

### Pairs where no interaction was expected (6)

5 of 6 found nothing in either label. The sixth, amlodipine + metformin, was my mistake, not the label's. The metformin label lists calcium channel blockers among drugs that can raise blood sugar. **Labels hold real interactions that a hand-made "no interaction" list misses**, so the test set's negative pairs need clinician review.

## Licensing

Checked on 2026-12-13 from each provider's own terms pages. This is not legal advice.

| Source | Licence | Public app | Commercial later | Notes |
|---|---|---|---|---|
| RxNorm / RxNav APIs (NLM) | Public domain. The APIs need no licence, apart from one proprietary function we don't need | Yes | Yes | Show NLM's attribution and no-endorsement statement. Limit 20 requests/second per IP; NLM suggests caching results for 12 to 24 hours |
| openFDA drug labels | CC0 1.0 (public domain) | Yes | Yes | Attribution requested, not required. Without a key: 240 requests/minute and 1,000/day. A free key raises this to 120,000/day |
| DailyMed (NLM) | Not stated on the pages read | Linking: yes | Linking: yes | We only link to it. The label text itself comes from openFDA (CC0) |
| NLM Clinical Tables (RxTerms, the page's suggestions) | Free to use | Yes | Not stated | Do not send personal data. About 25 requests/second |
| DrugBank | Interaction data is CC BY-NC 4.0 | Unclear | No, needs a paid licence | Academic downloads are paused |
| ONC high-priority interaction list | Not verified | | | The healthit.gov page could not be found |
| First Databank, Micromedex | Commercial | Paid | Paid | |

NLM attribution text to show in the app: "This product uses publicly available data from the U.S. National Library of Medicine (NLM), National Institutes of Health, Department of Health and Human Services; NLM is not responsible for the product and does not endorse or recommend this or any other product."

Suggested openFDA credit: "Data provided by the U.S. Food and Drug Administration."

## Problems found

1. **Which label to use.** One ingredient can have dozens of labels from different makers, products and formulations. The script picks the newest, which sometimes gives an odd choice: a methotrexate injection (Rasuvo), a sildenafil oral film (Vybrique), and an over-the-counter antacid chew for calcium carbonate. Before P3, choose a rule, for example prefer the original brand's label (an NDA application number) and prescription over OTC labels.
2. **Clean passages.** Labels arrive as long text with tables flattened into it. A quote cut by sentence can come out as a fragment, for example "spironolactone, triamterene, amiloride) (see OVERDOSAGE )." P3 needs passages split by label subsection (7.1, 7.2, ...) and table row, so each passage the model sees is complete and can be quoted exactly.
3. **A mention is not always a warning.** The ibuprofen label names warfarin in a passage about studies that "failed to show" an effect on clotting. Finding a name proves only that a passage exists. Whether it supports the claim is still a job for the model, the verifier and clinician review (see the known limit in D4).
4. **Classes need mapping.** 12 of 44 label directions name only a class. To find these, the retriever needs each medicine's classes. The spike used a hand-made list. RxNorm's RxClass API is the place to look for a maintained one.
5. **Over-the-counter labels.** Aspirin, acetaminophen and antacid labels use consumer wording such as "blood thinning (anticoagulant)". They should be searched too, but the prescription label on the other side of the pair usually has the clearer passage.
6. **Rate limits.** Without a key, openFDA allows 1,000 requests a day per IP. Get a free key before a demo, and cache labels on our side, which their terms allow. The spike's cache is 298 MB for 36 medicines because each search returns up to 100 full labels; storing only the chosen label would be far smaller.

## Recommendation

- Use **RxNorm** to resolve names and ingredients, and **openFDA drug labels** for the interaction passages, with a **DailyMed link** as the source URL shown to users.
- Search **both labels** in each pair, and look for the other medicine **by name and by drug class**.
- Don't use DrugBank, First Databank or Micromedex in PoC 1. The licences don't allow it without a paid agreement.

Recorded as D14 in [design-decisions.md](../design-decisions.md).

## Next steps

- **P2 (duplicate ingredients):** RxNorm already maps brands to ingredients, so this can start now.
- **Before P3:**
  - Set the label-choice rule.
  - Write the passage splitter.
  - Look at RxClass for drug classes.
  - Get an openFDA key.
- **Test set:** have a clinician review the pairs, especially the "no interaction" ones.
- **Still to check:** the DailyMed terms page and the ONC list.

## Rerun

    cd poc/spike
    python3 -I p1_sources.py

Responses are cached in `poc/spike/.cache/`, which git ignores. Delete it to fetch fresh labels.
