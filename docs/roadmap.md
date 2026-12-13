# MedsCheck Roadmap

Companion to [prd.md](prd.md). The PRD says what and why; this file says in what order. See also [architecture.md](architecture.md), [design-decisions.md](design-decisions.md), [poc-system-prompt.md](poc-system-prompt.md) and [evals.md](evals.md) (what to test for each increment below).

Every increment keeps the non-negotiables from the PRD:
- **No source, no answer:** any claim without a retrievable source is replaced by "I am unable to find the answer".
- **No data stored:** medicine lists are never saved or logged.
- **Disclaimer:** results always direct users to a doctor or pharmacist.

Scope and exit criteria below are drafts. `[ASSUMPTION]`

## Summary

| Increment | Purpose | Main PRD stories covered |
|---|---|---|
| Pre-PoC demo | Runnable skeleton: React front end sends a structured medicine list (name, optional strength) to a FastAPI API served by Uvicorn. No drug data or LLM yet. See [poc/README.md](../poc/README.md) | Medicine list editor (basic) |
| PoC 1 (US) | Demo sourced answers, or an honest "unable to find", for a small set of US medicines: names from RxNorm, interaction text from US drug labels (openFDA/DailyMed) or other licensed sources | Source link per risk, no source / no answer |
| PoC 2 (India) | Repeat the PoC 1 results for common Indian medicines and brand names | Same, plus Indian brand matching |
| Version 1 | Usable by real patients in India, safe and private | All must-haves |
| Version 2 | Add medicines by photographing the medicine strip (agent-based extraction) | New; PRD nice-to-have "photograph" story, strips only |
| Version 3 | Add medicines by uploading a handwritten prescription (agent-based extraction) | New; PRD nice-to-have "photograph a prescription" story |
| Version 4 | Better matching, more context, easier for elderly users and caregivers | Should-haves |
| Version 5 | Reach and convenience | Nice-to-haves |
| Later phase (not scheduled) | Save medicines per user | Changes the "no data stored" promise |

## PoC 1: Prove the sourcing approach on US medicines

**Question to answer:** Can we reliably return a sourced interaction or duplicate result, and reliably refuse when no source exists?

**Why US first:** RxNorm and US drug labels are free, and their text can be quoted and linked. India has no free, structured equivalent yet. Interactions are between ingredients, not brands, so most of this work carries over to PoC 2. See D13 in [design-decisions.md](design-decisions.md).

**Sources** `[ASSUMPTION]`
- **RxNorm** (US National Library of Medicine): standard names, brand-to-ingredient mapping and RxCUI identifiers. The web page already uses it for suggestions.
- **openFDA drug labels or DailyMed:** the "Drug Interactions" section of each label, quoted and linked.
- **Other interaction databases** only if their licence allows this use. See [research/rxnorm_drug_interaction_reference.md](research/rxnorm_drug_interaction_reference.md). The RxNav interaction API was discontinued in January 2024.

**Increments**
1. **P1: Data source spike.** Confirm licensing and retrievability of RxNorm and openFDA/DailyMed, and load a small set (about 30 common US medicines, by generic name). Check how often a label names the other medicine and how often it names only a drug class (for example "NSAIDs"). Done 2026-12-13: see [research/p1-data-source-spike.md](research/p1-data-source-spike.md).
2. **P2: Duplicate ingredient check.** Use RxNorm to map US brand names to active ingredients for the small set and flag duplicates. No LLM needed yet. Built 2026-12-13 in `poc/api/ingredients.py`, with the eval in `poc/api/eval_duplicates.py`.
3. **P3: Sourced interaction lookup.** For a medicine pair, retrieve the matching source passage and its link. Built 2026-12-13 in `poc/api/interactions.py`, with the eval in `poc/api/eval_interactions.py`: 23 of 23 known pairs found a passage, and none of the 5 no-interaction pairs did.
4. **P4: Grounded explanation.** Use the LLM to explain only what the retrieved passage says, in plain language, with the link attached. Built 2026-12-13 in `poc/api/explain.py`, with the code verifier (D4) included so no unverified output is ever shown. Eval: `poc/api/eval_explanations.py`.
5. **P5: Refusal path.** Return "I am unable to find the answer" when retrieval finds nothing. Add an automated check that rejects any explanation not traceable to a retrieved passage.
6. **P6: Bare-bones UI.** Use the existing mockup layout: medicine list, "Evaluate medicines" button and a results view.
7. **P7: Name lookup privacy.** Decide where the server looks up medicine names. Since P2, it sends each name, one at a time, to NLM's public RxNav and RxTerms services, and since P3 each ingredient name to openFDA and RxClass. The user can't switch this off. The alternative is a local copy of RxNorm (NLM's RxNav-in-a-Box). Open decision: see D15 in [design-decisions.md](design-decisions.md). `[NEEDS INPUT]`

**Pipeline phases** (see "Pipeline phases" in [architecture.md](architecture.md) and D12 in [design-decisions.md](design-decisions.md)) `[ASSUMPTION]`

| Phase | Adds | Built in |
|---|---|---|
| 1 | Agentic query | P1-P6 above |
| 2 | Input sanitizing in code | After Phase 1 |
| 3 | Judge agent | After Phase 2 |
| 4 | Guardrail agent | After Phase 3 |
| 5 | Output sanitizer/masker | After Phase 4 |

The exit criteria below must still pass after each phase.

**Out of scope:** Indian brand names and Indian-only products (PoC 2), strength handling, patient context fields, polish, accessibility work, hosting at scale.

**Demo labelling:** The demo says it uses US drug information, so nobody takes it as covering Indian medicines.

**Exit criteria**
- Zero unsourced claims across a test set of at least 50 queries, including deliberately unanswerable ones.
- 100% of unanswerable queries return "I am unable to find the answer".
- Licensing of the chosen sources is confirmed.
- Confirmed with the LLM provider: no data retention.

## PoC 2: Extend to Indian medicines

**Question to answer:** Does the PoC 1 pipeline give the same sourced-or-refuse results for medicines as Indian patients name them?

**Approach:** Keep the PoC 1 pipeline and add an Indian brand-to-ingredient layer in front of it. Indian brands whose ingredients are in RxNorm reuse the US interaction sources. Ingredients with no source are reported as "I am unable to find the answer" until an Indian source covers them. `[ASSUMPTION]`

**Increments**
1. **P8: Indian data source spike.** Find sources for Indian brand names and their ingredients (for example CDSCO; see [Reference-CDSCO-India.html](Reference-CDSCO-India.html)), confirm licensing, and load about 30 common Indian medicines.
2. **P9: Brand and name matching.** Map Indian brands to ingredients, including fixed-dose combinations, and handle name differences such as paracetamol/acetaminophen and salbutamol/albuterol.
3. **P10: Duplicate check for Indian brands.** Flag the same ingredient across brands, including inside combinations (for example two products that both contain paracetamol).
4. **P11: Gaps.** Ingredients with no source (for example nimesulide, which is not sold in the US) return "I am unable to find the answer". Record which gaps an Indian source could fill.
5. **P12: UI.** Suggestions include Indian brand names. Results say which medicines were checked and against which source.

**Out of scope:** Ayurvedic and herbal products (V5.3), languages other than English (V5.2), full coverage of Indian brands (V1.2).

**Exit criteria**
- The PoC 1 exit criteria still pass.
- Zero unsourced claims and 100% "unable to find" for unanswerable queries, on a test set of at least 50 queries built from Indian medicines.
- Brand-to-ingredient coverage of the small set is documented, with every unmatched brand listed.
- Licensing of the Indian sources is confirmed.

## Version 1: Safe and usable launch

**Goal:** Real patients can check a medicine list and trust the result, with privacy and the disclaimer built in.

**Increments**
1. **V1.1: Full list editor.** Name plus optional strength, add and remove rows, input validation.
2. **V1.2: Wider medicine coverage.** Expand the Indian brand-to-ingredient mapping, with a documented coverage rate.
3. **V1.3: Duplicate and interaction results.** Plain-language explanation with source link for each flagged risk, and a clear "unable to find" state per item.
4. **V1.4: Disclaimer and "Before evaluating" notice.** Visible on every results page.
5. **V1.5: Privacy enforcement.** No storage, no logging of lists, no list contents in analytics. Verified by an audit of logs and storage.
6. **V1.6: Error handling.** If data sources are down, show an error and no AI-generated claims.
7. **V1.7: Clinical review.** A clinician reviews the 200-list test set and the wording of results.
8. **V1.8: Legal review and limited release.** Sign-off on disclaimers, then a small pilot group.

**Exit criteria**
- At least 95% recall on the clinician-reviewed duplicate and interaction test set.
- No confirmed unsourced or hallucinated claims in the pilot.
- Privacy audit passed.
- Legal and clinical sign-off.

## Version 2: Add medicines from a photo of the medicine strip

**Goal:** A patient photographs a medicine strip (or box) and the tool reads the medicine name and strength, so they don't have to type. This is especially useful for elderly users.

**Approach:** An agent-based workflow. The agent gets a photo, decides whether it is readable, reads the text, looks the name up in the trusted drug data, and asks the patient to confirm. Whether this needs a true agent (it chooses its own steps) or a fixed workflow (steps are set in advance) is a design decision for the first increment. Start with the simplest design that meets the exit criteria. `[ASSUMPTION]`

**Rules that carry over from the PoC**
- **Read, don't guess:** Only text actually visible in the photo can become a medicine name. Anything unclear is reported as "I can't read this", never filled in from the agent's own knowledge of what the strip "probably" is.
- **The patient confirms:** Extracted names are shown for the patient to confirm or correct before any evaluation runs. Nothing is evaluated automatically from a photo.
- **No images stored:** The photo is processed in memory and discarded. It is never saved, logged or used for training. Photo metadata (for example location) is removed on upload.

**Increments**
1. **V2.1: Upload and image check.** Upload from camera or gallery, with checks for blur, glare and cut-off text, and a clear "please retake" message.
2. **V2.2: Text extraction from a strip.** Read the brand name, strength and, where printed, the active ingredient. Return the exact text read, with a confidence level for each field.
3. **V2.3: Match to the drug data.** Match the extracted name to the trusted data source and return candidates. Unmatched names go to "unable to identify".
4. **V2.4: Confirm and edit screen.** The patient sees what was read next to the photo, then confirms, edits or removes each medicine. Confirmed medicines join the normal medicine list.
5. **V2.5: Multiple strips and boxes.** Several medicines in one photo, or several photos in one session.
6. **V2.6: Agent workflow.** Chain steps V2.1-V2.4 with retry ("try a closer photo") and escalation ("type it instead"). Cap the number of steps and the time per photo.
7. **V2.7: Test set and review.** Build a test set of real Indian strips (varied lighting, languages and print quality) with the consent and privacy rules below.

**Out of scope for Version 2:** handwritten text, expiry or batch checks, counterfeit detection, reading dosage schedules.

**Exit criteria** (targets are drafts) `[NEEDS INPUT]`
- At least 95% of names the patient confirms match the strip, and no medicine is added without the patient's confirmation.
- For unreadable photos, the tool says it can't read them rather than guessing (100% on a set of deliberately unreadable test photos).
- No image is stored or logged, shown by a storage and log audit.
- At least 70% of elderly test users add a medicine from a photo without help.

## Version 3: Add medicines from a handwritten prescription

**Goal:** A patient uploads a photo of a handwritten prescription and the tool pulls out the medicines, so the full list from several doctors can be checked together.

**Approach:** A second agent-based workflow, built on the Version 2 pipeline. Handwriting is much harder to read than printed strip text, so this version is stricter about uncertainty. `[ASSUMPTION]`

**Rules that carry over, and added ones**
- Same as Version 2: read don't guess, the patient confirms, no images stored.
- **Show uncertainty per line:** Each extracted line has a confidence level. Low-confidence lines are highlighted for the patient to check and are never silently resolved.
- **Offer candidates, never decide:** When a handwritten word could be several medicines, show the options from the drug data and let the patient choose, or skip it.
- **Instructions are shown, not used:** Dose and frequency text (for example "BD", "1-0-1") is shown back to the patient for confirmation, but the evaluation uses only medicine names and strength until dose handling is clinically reviewed. `[ASSUMPTION]`

**Increments**
1. **V3.1: Prescription upload.** Camera or gallery, multi-page support, image quality checks and straightening of tilted photos.
2. **V3.2: Layout reading.** Separate the medicine lines from doctor details, patient details, clinic stamps and notes.
3. **V3.3: Handwriting extraction.** Read each medicine line, including common prescription shorthand (for example "Tab", "Cap", "Syr"), with the exact text read and a confidence level.
4. **V3.4: Match with candidates.** Match to the drug data, return ranked candidates for unclear words, and send unmatched lines to "unable to identify".
5. **V3.5: Review screen.** Prescription image beside the extracted lines. The patient confirms, picks a candidate, edits or removes each line.
6. **V3.6: Agent workflow.** Chain the steps with retries (for example "re-read this line") and a clear handoff to manual entry. Cap steps and time.
7. **V3.7: Test set and clinical review.** A test set of real handwritten prescriptions, reviewed by a pharmacist or clinician.

**Out of scope for Version 3:** dose or frequency analysis, interpreting doctor's notes or diagnoses, printed lab reports.

**Exit criteria** (targets are drafts) `[NEEDS INPUT]`
- On the reviewed test set, at least 90% of medicine lines are either correct or flagged as low confidence, and fewer than 1% are wrong and flagged as confident.
- Unreadable lines are never filled in (100% on deliberately illegible test samples).
- No image is stored or logged.
- Pharmacist or clinician sign-off.

## Version 4: Better matching, context and accessibility

**Goal:** Better relevance for the people who need it most.

**Increments**
1. **V4.1: Questions to ask your doctor.** A short, sourced list generated from the flagged risks.
2. **V4.2: Optional patient context.** Age, medical conditions and formulation fields that refine results, with sources.
3. **V4.3: Smarter name matching.** Spelling tolerance and suggestions as the user types.
4. **V4.4: Elderly-friendly design.** Large text, simple wording, high contrast, tested with elderly users (target 70% unaided completion).
5. **V4.5: Severity levels.** Only if clinical advisors define them and sources support them.
6. **V4.6: Quality monitoring without stored lists.** Aggregate, anonymous counts only.

**Exit criteria**
- Usability target met with elderly users.
- Brand-name match rate improved over V1 on the test set.

## Version 5: Reach and convenience

**Goal:** Make it easier to use and share.

**Increments**
1. **V5.1: Print or share results.** For caregivers to bring to the doctor, generated on the user's device without saving anything on the server.
2. **V5.2: Hindi and other Indian languages.** Priority order to be decided. Includes reading strips and prescriptions in those languages.
3. **V5.3: Supplements, herbal and Ayurvedic products, and food interactions.** Only where trusted sources exist.

## Later phase (not scheduled): Save medicines per user

**Goal:** A patient can keep their medicine list between visits, so they don't retype it and can see changes over time.

**Why it is separate:** Today the product promises that no medicine list is saved. This feature is the first one that breaks that promise on purpose, so it needs its own decision, consent flow and privacy review before any build. See [design-decisions.md](design-decisions.md), D11. The phase has not been placed in a version yet. `[NEEDS INPUT]`

**Questions to settle first**
- Saving is opt-in only, so people who don't sign in keep the no-storage behaviour. `[ASSUMPTION]`
- How do users sign in, and what is the minimum personal data we hold?
- Where is the data stored, how is it protected, and how can a user delete it?
- What do Indian data protection rules require for health data, and who owns that review?
- The "not saved on the servers" wording in the UI must change before launch.

**Increments (draft)**
1. **L.1: Decision and legal review.** Write the privacy design, consent wording and retention rules.
2. **L.2: Sign-in and consent.** Opt-in account creation with a clear explanation of what is saved.
3. **L.3: Saved list.** Store names and strengths only, never results, images or model output.
4. **L.4: Delete and export.** The user can see, export and delete everything we hold.

## Backlog: medicines not in the list

Context: `../poc/medscheck-minimal-circle.html` only accepts medicines picked from the suggestion list. The built-in list has about 190 names, so many real medicines are missing. These items cover how the page and backend should handle that.

### 1. Use a bigger medicine source

- Set `USE_NLM = true` to use the NLM RxTerms list, or serve suggestions from our own backend (RxNorm).
- Serving from the backend lets us control privacy: typed text does not go to an outside service.
- Add brand names and non-US names (e.g. Paracetamol, Salbutamol).
- See [Reference-RxNorm.html](Reference-RxNorm.html) for what RxNorm is.

### 2. Show a clear "no match" state

- Keep "No matching medicine found. Check the spelling."
- Add "Did you mean…" using fuzzy matching, because drug names are often mistyped.
- RxNorm has an approximate-match service that can do this.

### 3. Offer "Add as typed", flagged as unverified

- Let the user add text that is not in the list (regional brand, herbal product, supplement).
- Show it as a different chip (e.g. dashed border, "unverified").
- Send it to the backend, which reports "I am unable to find the answer" for it.
- **Decision needed:** this changes the current rule "only pick from suggestions". Strict (current) keeps data clean but can block users with uncommon medicines.

### 4. Never let an unknown entry look checked

- The results must say, for each medicine, whether it was checked or not checked.
- Never show "no interactions found" without making clear which medicines were covered.
- Send the user to a pharmacist for any medicine that was not checked.

### 5. Do not ask the model to guess

- An unrecognized name must not go to the LLM for a best guess.
- It either matches a source record, or it is reported as "unable to find".
- This follows the design rules in `CLAUDE.md` and `docs/design-decisions.md`.

### Suggested order

1. Larger source (item 1)
2. "Add as typed" with the unverified chip (item 3)
3. Checked / not checked line in the results (item 4)
4. "Did you mean…" (item 2)
5. Keep item 5 as a rule throughout

### Related

- The page and `poc/api` both limit the list to 2 to 15 medicines.

## Cross-cutting decisions needed before the PoC

These come from the PRD's open questions. `[NEEDS INPUT]`
- Are the US sources for PoC 1 (openFDA, DailyMed, RxNorm) licensed for this use?
- What exactly counts as "has a source" (direct quote, specific page, matching entry)?
- LLM provider is decided: Anthropic, `claude-opus-5-5` (see [design-decisions.md](design-decisions.md), D1). Still open: confirm data retention terms for our account.
- Who is the clinical reviewer?
- What does the "no data stored" promise allow for debugging and metrics?

Needed before PoC 2:
- Which trusted databases for Indian medicines, and are they licensed for this use?

Needed before Version 2:
- How do we collect a test set of real strips and handwritten prescriptions with patient consent, with personal details removed and without breaking the "no data stored" promise?
- Do images go to the same LLM provider, and do its retention terms cover images?
- Is a fixed workflow enough, or does the extraction need a true agent that chooses its own steps?
