# Architecture (PoC)

How the PoC fits together. The reasons behind each choice are in [design-decisions.md](design-decisions.md). The PoC 1 demo is a FastAPI API (`poc/api`) and a Vite + React page (`poc/web`); how to run it is in [poc/README.md](../poc/README.md). Hosting is not chosen yet. `[NEEDS INPUT]`

Diagrams of this flow are in [MedsCheck-Architecture-Presentation.md](MedsCheck-Architecture-Presentation.md) (management and engineering views) and [MedsCheck-Overview-Deck.html](MedsCheck-Overview-Deck.html) (slides). Those files are the visual versions; this file is the written reference.

## Request flow

```
Patient enters medicines (name + optional strength)
        |
        v
1. Normalise names          -> match brand names to active ingredients
        |
        v
2. Retrieve passages        -> trusted drug data source; each passage gets an ID (S1, S2, ...)
        |
        v
3. Call the model           -> medicines + passages in; JSON out (schema in poc-system-prompt.md)
        |
        v
4. Verify in code           -> IDs exist, quotes appear word for word, no evidence = dropped
        |
        v
5. Assemble the result      -> findings, "unable to answer" items, source links from our records,
        |                      fixed disclaimer
        v
Results page (no medicine list stored; a failed model call is logged, see D20)
```

Step 2 can go further for pairs the two chosen labels say nothing about. Both parts are on by default when their packages are installed (D24):

```
chosen label of each medicine
        |
        v
router (code) --nothing found--> all US labels of both medicines, from the index (D19)
        |                                       |
        |<--------------------------------------+
        v
router (code) --both labels warn about the same serious risk--> finder agent -> gate (code)
        |                                                       -> reviewer agent -> decision (code)  (D20)
        v
passages for step 3
```

## Components

| Component | Job | Roadmap step | Code (PoC 1) |
|---|---|---|---|
| Name matcher | Brand name to active ingredient; flags unmatched names and shared ingredients | P2, P9 | `poc/api/ingredients.py` |
| Retriever | Finds passages for each medicine and each pair | P1, P3, P8 | `poc/api/interactions.py` |
| Router | Decides in code what a pair needs next, and records why (D19, D20) | Branch `agentic-retrieval` | `poc/api/router.py` |
| Label index | Every distinct passage of all US labels, searchable by words and by meaning (D19) | Same | `poc/api/label_index.py` |
| Investigator | Two agents that look for a serious risk both labels share (D20). The finder may use one passage from a third medicine's label that names one of the two (D23) | Same | `poc/api/investigator.py` |
| Prompt + model call | Produces the structured answer from retrieved passages only | P4 | `poc/api/explain.py` (`build_request`, `call_model`) |
| Verifier | Enforces "no source, no answer" | P5 | `poc/api/explain.py` (`verify`); built with P4 so no unverified model output is ever shown. P5 adds its evals |
| Result builder | Merges verified output, looks up titles and URLs, adds the disclaimer | P5, P6 | `poc/api/main.py` (response); `poc/web/src/App.jsx` (wording) |
| UI | Medicine list editor, "Evaluate medicines" button, results view | P6 | `poc/web/src/App.jsx` |

## External services (PoC 1)

Every outside service the demo calls. The reasons for choosing them are in D14 of [design-decisions.md](design-decisions.md). The privacy question about sending names to them is D15, which is open.

| Service | Run by | Used for | Called from | Receives |
|---|---|---|---|---|
| openFDA drug labels | FDA | The interaction text: label sections such as Drug Interactions, Warnings and Contraindications | API | One ingredient name per request, taken from RxNorm |
| RxNorm (RxNav API) | NLM | Medicine name to active ingredients. Also the browser's backup suggestions when RxTerms finds nothing, for older or discontinued names (for example "Coumadin") and near spellings: approximate search, then the properties of up to 5 matches, keeping only brand and ingredient names | API; browser (backup suggestions) | API: one medicine name per request, as the user picked it. Browser: the typed text, 4 or more letters, only when RxTerms found nothing, then up to 5 RxNorm IDs |
| RxClass (RxNav API) | NLM | Each ingredient's drug classes (for example "Nonsteroidal Anti-inflammatory Drug"), so class-level warnings are found | API | One RxNorm ingredient ID per request |
| RxTerms (Clinical Tables) | NLM | Suggestions while the user types, when the page's RxNorm switch is on. Also the API's backup name lookup when RxNav doesn't know a name (for example "Toprol Xr") | Browser (suggestions); API (backup lookup) | Browser: the typed text, 3 or more letters. API: one medicine name |
| DailyMed | NLM | The "Source: DailyMed" link for each passage, built from the label's set ID | Neither: it's only a link the user can open | Nothing |
| Claude API (`claude-opus-5-5`) | Anthropic | Plain-language explanations of the label passages (P4) | API | One request per evaluation: the medicine names, their ingredients and the retrieved passages. Sent only when at least one pair has passages. Retention terms not yet confirmed (D8) |
| Claude API (`claude-haiku-5-5`) | Anthropic | The investigator agents (D20). On by default (D24) | API | Two ingredient names from RxNorm, one risk, and label passages. Only for pairs the router sends there |
| OpenAI embeddings (`text-embedding-3-small`) | OpenAI | Builds the label index (D19). Optional | API, at build time only | Public label text. Nothing a user enters |

**How interactions are found:** there is no interaction database. For each pair, the retriever (P3) searches each medicine's openFDA label for the other medicine's ingredient name or one of its drug classes, and returns the matching passages word for word. A match proves that a passage mentions both medicines, not that it describes a risk. Explaining and checking that is P4 and P5. NLM's RxNav interaction API, the free alternative, was discontinued on 2 January 2024. DrugBank's interaction data is non-commercial only, and First Databank and Micromedex need paid licences.

**Licences and attribution** (checked 2026-12-13; details in [research/p1-data-source-spike.md](research/p1-data-source-spike.md)):

| Service | Licence | Attribution | Limits |
|---|---|---|---|
| openFDA | CC0 (public domain) | Requested, not required. The page footer credits FDA and says FDA hasn't endorsed the product | 240 requests a minute. 1,000 a day without a key, 120,000 with a free key (`OPENFDA_API_KEY`) |
| RxNorm, RxClass (RxNav) | Public domain; the APIs need no licence | NLM's attribution and no-endorsement statement, shown in the page footer | 20 requests a second per IP |
| RxTerms (Clinical Tables) | Free to use | Appreciated, not required. Covered by the NLM statement | About 25 requests a second. Don't send personal data |
| DailyMed | Terms page not read | None needed for links | None |
| Claude API | Commercial terms of the account holder's Anthropic Console organization | None | The organization's rate limits; billed per token |

Neither NLM's nor FDA's name or logo may be used to suggest endorsement.

**Local RxNorm (optional, D22):** with `MEDSCHECK_LOCAL_RXNORM=1`, the API looks names up in its own copy of RxNorm and sends NLM only the names that copy doesn't have. Labels (openFDA), drug classes (RxClass) and the browser's suggestions (RxTerms) still come from the online services.

**Caching:** the API keeps each chosen label and each ingredient's drug classes in memory for a day, keyed by RxNorm ingredient ID. This is public data. No medicine list or typed name is kept.

## Pipeline phases

The PoC builds this flow in five phases. Each phase keeps everything before it and adds one stage. The reasons are in D12 of [design-decisions.md](design-decisions.md).

```
Phase 1: Input -> agentic query -> Reply
Phase 2: Input -> Sanitize input -> agentic query -> Reply
Phase 3: Input -> Sanitize input -> Judge -> agentic query -> Reply
Phase 4: Input -> Sanitize input -> Judge -> Guardrail -> agentic query -> Reply
Phase 5: Input -> Sanitize input -> Judge -> Guardrail -> agentic query -> Output sanitizer/masker -> Reply
```

| Stage | Runs as | Added in | Job |
|---|---|---|---|
| Agentic query | Code and model | Phase 1 | The request flow above: normalise, retrieve, call the model, verify, assemble |
| Sanitize input | Code | Phase 2 | Trim and normalise text, limit lengths and list size, reject unexpected characters and fields |
| Judge | Agent | Phase 3 | Decide whether the input is a plausible medicine list `[ASSUMPTION]` |
| Guardrail | Agent | Phase 4 | Stop requests the product must not serve, such as dosing advice or embedded instructions `[ASSUMPTION]` |
| Output sanitizer/masker | Code `[ASSUMPTION]` | Phase 5 | Mask personal data and remove unsafe markup or wording from the reply `[ASSUMPTION]` |

Rules for every phase, including Phase 1:

- "Agentic query" keeps D2: our code retrieves the passages, and the model sees only those. `[ASSUMPTION]`
- Verification (D4) and the fixed disclaimer (D5) are inside "agentic query -> Reply". No phase shows unverified model output.
- The output sanitizer/masker is an extra check. It does not replace verification.
- The Judge and Guardrail can block a request or let it through. They do not add medicines or claims.
- If a stage fails or errors, the request stops with a standard message. It does not skip the stage.
- No stage stores or logs the medicine list (D8), including the reasons for a blocked request.

### How later versions fit

New features plug into these stages and do not bypass them. `[ASSUMPTION]`

| Version | Change to the pipeline |
|---|---|
| 1 | All five stages hardened; input rules cover name and optional strength |
| 2 and 3 | Photo agent runs before "Input". Names the patient confirms enter at Sanitize input. Images need their own upload checks |
| 4 | Sanitize input and Judge cover the optional patient context fields; masking covers them too |
| 5 | Sanitize input, Judge, Guardrail and output checks cover each added language and product type |
| Saved list (later) | A saved list enters at "Input" and passes every stage again |

## Later versions: photo agent (Versions 2 and 3)

Not part of the PoC. Versions 2 (medicine strips) and 3 (handwritten prescriptions) add an agent in front of the name matcher. See D10 in [design-decisions.md](design-decisions.md) and the roadmap.

```
Patient uploads a photo
        |
        v
Photo agent         -> checks image quality, reads visible text, matches to the drug data
        |
        v
Patient confirms    -> sees what was read next to the photo; confirms, edits or removes each medicine
        |
        v
Name matcher        -> joins the normal flow above (steps 1-5)
```

- Only text visible in the image can become a medicine name. Unclear text is reported as unreadable.
- Nothing is evaluated until the patient confirms.
- Images are processed in memory and discarded. They are never saved or logged, and metadata is removed on upload.
- Handwritten lines carry a confidence level, and ambiguous words offer candidates from the drug data.
- Open: whether the same model provider may receive images, and whether a fixed workflow is enough or a true agent is needed. `[NEEDS INPUT]`

## Where the key promises are enforced

| Promise | Enforced by |
|---|---|
| Every claim has a source | Retriever supplies the only text the model may use (D2); verifier drops uncited or unquoted claims (D4) |
| No hallucinated answers; "unable to find" instead | Prompt rule plus `unable_to_answer` field (D7); verifier moves failures there (D4) |
| Always direct users to a professional | Fixed disclaimer added by code (D5); questions for the provider in each finding |
| Never says "safe" | Prompt rule and neutral empty-result message (D6) |
| No data stored | No persistence layer; counts-only logging; provider retention terms confirmed (D8) |

## Failure behaviour

- **Data source unavailable:** show an error. Do not call the model without passages.
- **Nothing retrieved for a medicine:** list it under "unable to answer". Do not call the model for it.
- **Model call fails or returns a response that doesn't match the schema:** show no model output at all, and say the explanations are unavailable. The code-sourced results (shared ingredients, label passages) are still shown, because they don't depend on the model.
- **All findings fail verification:** show only the "unable to answer" items and the disclaimer.
- **Model declines to answer (refusal stop reason):** treat as "unable to answer" and show the standard message.

## Data handling

- This describes the PoC and every version before the later saved-list phase (see D11 in [design-decisions.md](design-decisions.md)). That phase will add a user store and needs its own architecture section.
- Medicine lists live in memory for the length of one request.
- The outside services above receive single names or IDs, one per request, never the list or anything about the user (see [External services](#external-services-poc-1) and D15).
- Nothing is written to a database, file or log. Counts only may be logged.
- The model provider receives the medicine list and passages. Its retention terms must be confirmed before real patient data is used. `[NEEDS INPUT]`
- From Version 2, images are processed in memory and discarded under the same rule (D10).

## Not decided yet

- Hosting.
- Indian data sources and their licences (roadmap P8). The US sources for PoC 1 are chosen (D14).
- Whether to keep calling NLM's and FDA's public services or run them locally (D15).
- How the test set is stored and kept free of real patient data.
- Rate limiting and abuse protection for a public endpoint.
