# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Current state

PoC 1 (US medicines), steps P2 to P4 built. The only application code is in `poc/`: `poc/api` (FastAPI, `POST /api/evaluate`) and `poc/web` (Vite + React). The API looks up each medicine's ingredients in RxNorm (`poc/api/ingredients.py`), sending each name to NLM's RxNav and RxTerms services, and flags shared ingredients. With `MEDSCHECK_LOCAL_RXNORM=1` it first asks a local SQLite copy of RxNorm (`poc/api/rxnorm_db.py`, D22). `poc/api/rxnorm_server.py` is a read-only MCP server over that copy for the finder agent, off by default. For each pair it retrieves openFDA drug label passages that name the other medicine or its drug class (`poc/api/interactions.py`). `poc/api/explain.py` sends the passages to `claude-opus-5-5` for a plain-language explanation and verifies every quote in code before it is shown. It needs Anthropic credentials (`ant auth login` or `ANTHROPIC_API_KEY`). Two further steps, on by default when the packages in `poc/api/requirements-agent.txt` are installed (D24), search further: `poc/api/label_index.py` searches all labels in a local SQLite index (D19), and `poc/api/investigator.py` runs two Claude Haiku agents for risks both labels share (D20). `poc/api/router.py` decides which step runs. `poc/api/trace_pairs.py` sends test pairs to a local Phoenix (D21); never turn tracing on in the API. Run commands, the P2 eval and the done-when checks are in `poc/README.md`. There are no lint commands. The field is `strength`, not `dosage`.

`poc/*.html` are static mockups kept for reference. The React app follows the latest design, `poc/medscheck-minimal-circle.html`: names only (no strength field), picked from suggestions, 2 to 15 medicines. Suggestions come from the NLM RxTerms service by default, which receives the typed text. RxTerms lists only medicines sold in the US now, so when it finds nothing (4+ letters) the page asks RxNav's approximate search, which also knows discontinued brands such as Coumadin. `samples/` holds the prescription photo and analysis that started the project.

## Planning docs

- `docs/prd.md`: product requirements.
- `docs/roadmap.md`: PoC 1 (US medicines), PoC 2 (Indian medicines) and Version 1 to 5 increments with exit criteria.
- `docs/architecture.md`: PoC request flow, the outside services the demo calls (with licences and what each receives), and where each product promise is enforced.
- `docs/design-decisions.md`: decision log with reasons. Add a new entry to change a decision.
- `docs/poc-system-prompt.md`: the system prompt, output schema and verification checks for the LLM step.
- `docs/evals.md`: the evals to run for each roadmap increment.

## Design rules for the LLM step

Read `docs/design-decisions.md` before changing any of these.

- The model sees only passages our code retrieved, each with an ID. It must cite an ID and an exact quote for every claim.
- Code verifies every cited ID and quote before anything is shown. Unverified claims become "I am unable to find the answer". Never show unsourced model output.
- Titles and URLs shown to users come from our own source records, never from model output.
- The disclaimer is added by code. The model never says medicines are "safe" and never recommends starting, stopping or changing a dose.
- PoC model is `claude-opus-5-5` with `output_config.effort` set explicitly. Forced `tool_choice` and assistant prefill are rejected by this model. The API's built-in citations can't be combined with `output_config.format`, so we use our own source IDs.

## Product intent (from the mockup)

MedsCheck is a medicine interaction and risk checker. It is labelled "Prototype" in the header.

- **Frontend**: a single-page UI with nav (Home, About, How It Works, FAQ). The main card is a "Your medicine list" editor with these parts:
  - Each entry has a name and an optional strength, e.g. "Metformin 500 mg".
  - Entries can be removed, and an "Add another medicine" action adds more.
  - A "Before evaluating" notice says names alone may not be enough. Strength, formulation, age, and medical conditions can change the assessment.
  - An "Evaluate medicines" button submits the list to the backend.
- **Backend (planned)**: receives the medicine list, checks it against trusted drug information and interaction databases, and uses an LLM to produce the analysis.
- **Results**: potential risks, explanations, suggested next steps, and links to reliable sources.

## Constraints stated in the UI copy

These are product promises. Don't violate them in the implementation.

- **No data stored**: the medicine list is not saved on the servers. Don't add persistence or logging of user medicine lists. A later, opt-in "save medicines per user" phase is planned (`docs/design-decisions.md`, D11), but it is not scheduled. Don't build any storage until that decision is accepted.
- **Disclaimer**: the tool gives general information and is not a substitute for professional medical advice. Results must stay framed that way and must always direct users to a healthcare provider or pharmacist.
- **Sourcing**: results should cite and link reliable sources, not rely on LLM output alone.
- **Palette**: the visual style is a teal/green palette with dark-green primary buttons.
