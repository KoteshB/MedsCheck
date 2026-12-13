# Architecture (PoC)

How the PoC fits together. The reasons behind each choice are in [design-decisions.md](design-decisions.md). Stack, hosting and code layout are not chosen yet. `[NEEDS INPUT]`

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
Results page (nothing stored, nothing logged)
```

## Components

| Component | Job | Roadmap step |
|---|---|---|
| Name matcher | Brand name to active ingredient; flags unmatched names | P2, P8 |
| Retriever | Finds passages for each medicine and each pair | P1, P3, P7 |
| Prompt + model call | Produces the structured answer from retrieved passages only | P4 |
| Verifier | Enforces "no source, no answer" | P5 |
| Result builder | Merges verified output, looks up titles and URLs, adds the disclaimer | P5, P6 |
| UI | Medicine list editor, "Evaluate medicines" button, results view | P6 |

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
- **Model call fails or returns a response that doesn't match the schema:** show an error. Do not show partial output.
- **All findings fail verification:** show only the "unable to answer" items and the disclaimer.
- **Model declines to answer (refusal stop reason):** treat as "unable to answer" and show the standard message.

## Data handling

- This describes the PoC and every version before the later saved-list phase (see D11 in [design-decisions.md](design-decisions.md)). That phase will add a user store and needs its own architecture section.
- Medicine lists live in memory for the length of one request.
- Nothing is written to a database, file or log. Counts only may be logged.
- The model provider receives the medicine list and passages. Its retention terms must be confirmed before real patient data is used. `[NEEDS INPUT]`
- From Version 2, images are processed in memory and discarded under the same rule (D10).

## Not decided yet

- Programming language, framework and hosting.
- Which data source(s) and their licences (roadmap P1 for US sources, P7 for Indian sources).
- How the test set is stored and kept free of real patient data.
- Rate limiting and abuse protection for a public endpoint.
