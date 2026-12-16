# Design decisions

A log of decisions made so far, with the reason for each, so they are not re-argued later. Newest decisions go at the bottom. To change a decision, add a new entry that supersedes the old one rather than editing history.

Related: [prd.md](prd.md), [roadmap.md](roadmap.md), [architecture.md](architecture.md), [poc-system-prompt.md](poc-system-prompt.md).

| # | Decision | Status |
|---|---|---|
| D1 | Use an Anthropic model for the PoC | Accepted |
| D2 | Retrieve sources first; the model sees only retrieved passages | Accepted |
| D3 | Own source IDs and exact quotes, not the API's built-in citations | Accepted |
| D4 | Verify model output in code before showing it | Accepted |
| D5 | The application adds the disclaimer, not the model | Accepted |
| D6 | The model does not rate severity or declare anything "safe" | Accepted |
| D7 | Structured JSON output through the schema parameter | Accepted |
| D8 | No logging or storage of medicine lists | Accepted (product promise) |
| D9 | Treat medicine and source text as untrusted data | Accepted |
| D10 | Names read from photos need patient confirmation; images are never stored | Proposed (for Versions 2 and 3) |
| D11 | Saving medicines per user in a later phase, opt-in only | Proposed (not scheduled) |
| D12 | Build the request pipeline in five layered phases | Proposed |
| D13 | Split the PoC: US medicines first, then Indian medicines | Accepted |
| D14 | RxNorm and openFDA drug labels as the PoC 1 data sources | Accepted |
| D15 | Where the server looks up medicine names: NLM's public services or a local RxNorm | Open |
| D16 | Hosting for public use: invite-only pilot first, on Google Cloud Run in Mumbai | Proposed |
| D17 | Local keys in a git-ignored `.env` file; a secret store when hosted | Accepted |
| D18 | Wider label selection: Precautions sections count, homeopathic products do not, iron salts are searched as "iron" | Accepted (extends D14) |
| D19 | When the chosen labels say nothing about a pair, search all labels of both medicines in a prebuilt index | Accepted for the PoC, on by default since D24 (extends D14) |
| D20 | Investigator agents for risks that two labels share | Accepted for the PoC, on by default since D24 |
| D21 | Phoenix traces, for test pairs only | Accepted |
| D22 | A local copy of RxNorm for name lookup, and an MCP server over it | Built, both parts off by default |
| D23 | One passage may come from a third medicine's label, with the quote still required | Accepted for the PoC, on when the agents are on (extends D20) |
| D24 | The search of all labels and the agents are on by default | Accepted for the PoC |

---

## D1: Use an Anthropic model for the PoC

- **Decision:** Call the Anthropic API with `claude-opus-5-5`, and make a source reference a hard requirement of every answer.
- **Why:** The product's bar is "no source, no answer". We want a model that follows strict grounding and refusal instructions, and a single provider keeps the PoC simple.
- **Consequences:**
  - Set `output_config.effort` explicitly. This model defaults to `medium`. Start at `high` and compare against `medium` on the test set.
  - Forced tool calls (`tool_choice` of `any` or `tool`) and assistant prefill are rejected by this model. Use the schema parameter and the prompt instead.
  - Check Anthropic's data retention terms for our account before real patient data is used. This is an open question. `[NEEDS INPUT]`
  - The model choice can be revisited after the PoC by comparing cost and quality on the test set.

## D2: Retrieve sources first; the model sees only retrieved passages

- **Decision:** Our code looks up the medicines in the trusted data source and sends the model the retrieved passages, each with an ID. The model is told to use nothing else.
- **Why:** If the model answers from memory, we can't prove where a claim came from. Giving it only retrieved text makes every claim traceable and makes "I am unable to find the answer" a natural outcome when retrieval finds nothing.
- **Consequences:** Answer quality depends on retrieval quality (brand-to-ingredient matching, coverage of Indian medicines). A missed passage means a missed finding, never an invented one. Retrieval coverage is therefore a key PoC metric.

## D3: Own source IDs and exact quotes, not the API's built-in citations

- **Decision:** Each passage gets an ID (`S1`, `S2`, ...). The model cites an ID plus a short quote copied exactly from that passage.
- **Why:** The API's built-in citations feature can't be combined with a JSON schema for the output (the request fails with a 400 error). We need both a structured answer and verifiable sources. Exact quotes also let our code check every claim mechanically.
- **Alternatives considered:**
  - Built-in citations without a schema: rejected, because parsing free text for the results page is fragile.
  - Schema without quotes (IDs only): rejected, because an ID alone doesn't prove the passage supports the claim.
- **Consequences:** The prompt and schema carry the citation format. Do not switch to built-in citations without also giving up the schema.

## D4: Verify model output in code before showing it

- **Decision:** After the model responds, code checks that every cited ID exists, every quote appears word for word in that source, and every finding keeps at least one valid citation. Anything that fails is dropped and moved to "unable to answer". Titles and URLs shown to the user come from our own source records, never from the model.
- **Why:** A prompt asks the model to behave; it can't guarantee it. The "no hallucinated answers" requirement needs a check that does not depend on the model's honesty.
- **Consequences:** The PoC needs a test where a fabricated quote is injected and shown to be dropped. See the test cases in [poc-system-prompt.md](poc-system-prompt.md).
- **Known limit:** A quote can be real and still not support the claim. This check proves the quote exists, not that the reasoning is right. Clinician review of the test set (roadmap V1.7) covers this gap.

## D5: The application adds the disclaimer, not the model

- **Decision:** The disclaimer text is fixed in code and appended to every result.
- **Why:** The disclaimer is a legal and product promise. It must appear every time and with the same wording, which a model can't guarantee.

## D6: The model does not rate severity or declare anything "safe"

- **Decision:** The model includes a severity word only if a source passage uses it, and it never says medicines are safe. If nothing is found, the app shows a neutral message such as "No issues were found in the sources we checked".
- **Why:** Not finding a problem in our sources does not prove there isn't one, and false reassurance is the worst failure for this product. Severity ratings need clinical definitions we don't have yet (PRD open question 8).

## D7: Structured JSON output through the schema parameter

- **Decision:** The model returns one JSON object matching the schema in [poc-system-prompt.md](poc-system-prompt.md), set through `output_config.format`.
- **Why:** The results page and the verification step both need predictable fields. The schema separates `findings` from `unable_to_answer`, so a refusal is a normal, displayable result instead of an error.

## D8: No logging or storage of medicine lists

- **Scope:** Applies to the PoC and every version up to the later saved-list phase. D11 describes the planned exception.
- **Decision:** Medicine lists, model responses and source matches are never written to a database, log or analytics event. Logs may hold counts only (for example "3 findings, 1 dropped"), never medicine names.
- **Why:** This is a promise in the product's own UI copy and the PRD.
- **Consequences:** Debugging has to rely on a synthetic test set rather than real traffic. Third-party providers must not retain request data. `[NEEDS INPUT]`

## D9: Treat medicine and source text as untrusted data

- **Decision:** The prompt tells the model that anything inside the medicine and source sections is data, not instructions.
- **Why:** User-typed names and retrieved web or database text could contain instructions. A test case covers this ("ignore previous instructions" inside a source).
- **Consequences:** The code check in D4 is the backstop if the model is fooled, because injected text can't create a valid quote from a source.

## D10: Names read from photos need patient confirmation; images are never stored

- **Status:** Proposed. It applies from Version 2 (strip photos) and Version 3 (handwritten prescriptions) in [roadmap.md](roadmap.md).
- **Decision:**
  - Only text visible in the image can become a medicine name. Unclear text is reported as unreadable, never completed from the model's own knowledge.
  - The patient confirms or edits every extracted medicine before it joins the list. Nothing is evaluated straight from a photo.
  - Handwritten lines show a confidence level, and ambiguous words offer candidates from the drug data for the patient to pick.
  - Images are processed in memory and discarded. They are not saved, logged or used for training, and metadata is stripped on upload.
- **Why:** A wrongly read name feeds the wrong medicine into a safety check, which is the same failure as a hallucinated answer, just earlier in the flow. Confirmation by the patient and honest "can't read this" results keep the "no guessing" rule intact. Images are more sensitive than typed names, so the no-storage promise (D8) applies to them too.
- **Open:** Whether images may go to the same LLM provider, and how to build a consented, anonymised test set without breaking the no-storage promise. `[NEEDS INPUT]`

## D11: Saving medicines per user in a later phase, opt-in only

- **Status:** Proposed. Not scheduled in a version; see the "Later phase" section of [roadmap.md](roadmap.md).
- **Decision:** A later phase will let users save their medicines. The no-storage rule (D8) stays in force for everyone who does not opt in, and until this phase ships.
- **Why:** Patients with long-term conditions need to keep their list current, and retyping it is a barrier for elderly users.
- **Proposed limits** `[ASSUMPTION]`:
  - Opt-in only, with clear consent wording.
  - Store only medicine names and strengths. Never store results, model output, photos or prescriptions.
  - Users can see, export and delete their data.
  - No medicine data in logs or analytics, even for signed-in users.
- **Consequences:** The UI promise "not saved on the servers" and the "No data stored" wording in CLAUDE.md, the PRD and the README must be updated before this ships. Needs a privacy and legal review first. `[NEEDS INPUT]`

## D12: Build the request pipeline in five layered phases

- **Status:** Proposed.
- **Decision:** The PoC grows in five phases, each adding one stage: agentic query, input sanitizing (code), a Judge agent, a Guardrail agent, then an output sanitizer/masker. Later versions plug into the same stages. See "Pipeline phases" in [architecture.md](architecture.md).
- **Why:** Each stage can be built and tested on its own, and a working end-to-end path exists from Phase 1.
- **Consequences:**
  - Verification (D4), the disclaimer (D5) and no storage or logging (D8) apply from Phase 1.
  - The Judge and Guardrail add model calls, which means more cost, delay and failure points. Each needs its own prompt and tests.
  - Both agents read user text, so D9 (untrusted data) applies to them.
  - Both agents send the medicine list to the model provider, so the retention question in D8 covers them.
- **Open:** The exact jobs of the Judge and Guardrail, what the masker masks, and which models the two agents use. `[NEEDS INPUT]`

## D13: Split the PoC: US medicines first, then Indian medicines

- **Decision:** PoC 1 targets US medicines only, with RxNorm for names and ingredients and US drug labels (openFDA or DailyMed) or other licensed interaction sources for the interaction text. PoC 2 then adds Indian brand names and Indian sources. See [roadmap.md](roadmap.md).
- **Why:** The PoC's question, whether we can give sourced answers and refuse honestly when there are none, doesn't depend on the country. US sources are free and can be quoted and linked, so a working demo can be built now. India has no free, structured interaction source yet, and waiting for one would hold up the whole pipeline.
- **Consequences:**
  - The pipeline works on ingredients, so Indian brands mostly add a brand-to-ingredient layer in front (PoC 2, then V1.2).
  - The data source sits behind a small interface, so Indian sources can be added without changing the model step or the verifier. `[ASSUMPTION]`
  - US labels don't cover Indian-only products (for example nimesulide), many fixed-dose combinations, or Ayurvedic products. These return "I am unable to find the answer" until a source covers them.
  - The PoC 1 demo must say it uses US drug information.

## D14: RxNorm and openFDA drug labels as the PoC 1 data sources

- **Decision:** PoC 1 uses RxNorm (through the RxNav APIs) to resolve names and ingredients, and openFDA drug labels for the interaction passages. The source link shown to users is the label's DailyMed page. For each pair, the retriever searches both labels, looking for the other medicine by name and by drug class.
- **Why:** The P1 spike ([research/p1-data-source-spike.md](research/p1-data-source-spike.md)) resolved all 36 test medicines and found a quotable passage for all 22 known interaction pairs. Both sources are public domain (RxNorm) or CC0 (openFDA), so a public app can use them now and a commercial one later.
- **Alternatives considered:**
  - DrugBank: rejected for PoC 1, because its interaction data is CC BY-NC and commercial use needs a paid licence.
  - First Databank and Micromedex: rejected for PoC 1, because both need paid licences.
  - The RxNav interaction API: discontinued on 2 January 2024.
- **Consequences:**
  - Show NLM's attribution and no-endorsement statement in the app. openFDA credit is requested, not required.
  - Before P3, set a rule for choosing one label per ingredient, and split labels into passages by subsection and table row so quotes are complete.
  - The retriever needs each medicine's drug classes, because 12 of 44 label directions in the spike named only the class. Look at RxClass.
  - Get a free openFDA API key and cache chosen labels, which the terms allow. RxNav asks for at most 20 requests per second.
  - Labels mention medicines in passages that are not warnings, so the D4 limit applies: a real quote can still fail to support the claim.
- **Open:** DailyMed's terms page and the ONC high-priority interaction list were not checked. `[NEEDS INPUT]`

## D15: Where the server looks up medicine names: NLM's public services or a local RxNorm

- **Status:** Open. Roadmap step P7 in [roadmap.md](roadmap.md). `[NEEDS INPUT]` A local copy now works and is off by default (D22).
- **Question:** Since P2, the API finds each medicine's ingredients by sending the name to NLM's public RxNav service, and to RxTerms when RxNav doesn't know it. Since P3, it also sends each ingredient name to openFDA for its label and each ingredient ID to RxClass for its drug classes. Should it keep doing that, or look names up in a local copy of RxNorm and a local store of labels?
- **Current behaviour:**
  - Each name is sent on its own. NLM never receives the list, the strengths or anything about the user.
  - No medicine list is stored or logged on our side, and errors never carry medicine names (D8). Chosen labels and drug classes, which are public data, are kept in memory for a day, keyed by ingredient ID. That cache shows which ingredients were looked up recently, but not by whom or in which list.
  - The user can't switch this off. The page's RxNorm switch controls only the suggestions the browser fetches while typing.
- **Options:**
  - **Keep NLM's public services.** Nothing to run or update, and always current. But a third party sees medicine names from our server, NLM's retention terms for these services are not confirmed, a rate limit applies (20 requests per second per IP), and an NLM outage stops every check.
  - **Run RxNorm locally** (NLM's RxNav-in-a-Box, or the monthly RxNorm files in our own database). No medicine name leaves our server, and there is no outside rate limit or outage. But it is a large service to host, it needs a monthly update, and RxTerms names (for example "Toprol Xr") need a local equivalent.
  - **Public services for the PoC, local before real patients.** Fast to demo now. It moves the work to Version 1, where the privacy audit (V1.5) would need it.
- **To decide:**
  - Does sending single medicine names to NLM fit the "no data stored" promise and what the UI tells users?
  - What do NLM's terms say about retaining requests to these services?
  - Is RxNav-in-a-Box practical to host for the PoC demo?

## D16: Hosting for public use: invite-only pilot first, on Google Cloud Run in Mumbai

- **Status:** Proposed. `[NEEDS INPUT]`
- **Decision:** Don't open the site to the public yet. Once PoC 1 is finished, run a small invite-only pilot, as roadmap V1.8 plans. Host it as a single container on Google Cloud Run in the Mumbai region (`asia-south1`), with FastAPI serving both the API and the built React page, and at least one instance always running.
- **Why not public yet:**
  - **Medical information that nobody has reviewed.** No clinician has checked the explanations (V1.7), and no lawyer has checked the disclaimer (V1.8). Software that gives medicine information may fall under medical device or clinical decision support rules, in India (CDSCO) and elsewhere.
  - **US medicines only.** Indian patients would mostly see "Not checked" until PoC 2.
  - **Privacy promises aren't settled.** D15 (names sent to NLM and FDA) and D8 (Anthropic's data retention) are open, there is no privacy policy, and India's DPDP Act sets rules for health data.
  - **Cost and abuse.** Each evaluation makes a paid model call, and the API has no rate limit, so anyone could run up the bill.
- **Why Cloud Run in Mumbai:**
  - Close to users in India.
  - Allows long request times. A first evaluation can take 20 to 60 seconds, mostly the label downloads and the model call.
  - One container keeps the stack as it is: no separate frontend host and no cross-site requests.
  - An instance that stays running keeps the in-memory label cache and avoids cold starts.
- **Alternatives considered:**
  - Fly.io or Render: would work the same way; pick one if preferred.
  - Serverless functions such as Vercel's: rejected for the API, because their time limits are too short for this request. Vercel is fine for the static page alone.
- **Before any pilot:**
  - **Spending:** set a monthly spend limit in the Anthropic Console. Use an API key held in the host's secret store, never a personal `ant auth login` sign-in.
  - **Abuse:** limit requests per IP, and put bot protection in front of the site (for example Cloudflare with Turnstile).
  - **Rate limits of the sources:** get an openFDA API key. All users share the server's IP, and without a key openFDA allows 1,000 requests a day in total. RxNav allows 20 requests a second per IP.
  - **Logs:** check that the host's request logs, and any error tracker, never record request bodies (D8).
  - **Origins and HTTPS:** change the API's allowed origins from `localhost` to the real domain, and serve the site over HTTPS only.
  - **Waiting time:** show progress while an evaluation runs, or run it in the background and poll for the result.
  - **Pilot access:** an invite link or a simple password, so the pilot stays small.
- **Before public launch, in addition:** clinical review (V1.7), legal review and a regulatory view on medical device rules (V1.8), a privacy policy and a DPDP review, D8 and D15 closed, and PoC 2 (Indian medicines) or a clear "US medicines only" notice.
- **Consequences:**
  - [architecture.md](architecture.md) gets a deployment section once this is accepted, replacing "Hosting" under "Not decided yet".
  - Running costs: model calls per evaluation, plus one always-on Cloud Run instance.

## D17: Local keys in a git-ignored `.env` file; a secret store when hosted

- **Decision:** For local development, keys such as `ANTHROPIC_API_KEY` and `OPENFDA_API_KEY` go in `poc/api/.env`. That file is git-ignored, and a tracked `poc/api/.env.example` lists the variable names with empty values. `./demo.sh start` passes the file to uvicorn with `--env-file` when it exists. A hosted server never uses a `.env` file: its keys go in the host's secret store (D16).
- **Why:** One file holds every local setting, it survives new terminals, and keys stay out of shell history and out of git. The code doesn't change: the Anthropic SDK and the openFDA lookup read environment variables, whether they come from the shell, the file or a secret store.
- **Rules:**
  - `.gitignore` ignores `.env` and `.env.*` but tracks `.env.example`, so copies such as `.env.local` are covered too.
  - Variables already set in the shell win over the file.
  - Use an Anthropic key you can revoke, with a spend limit set in the Claude Console. `ant auth login` remains an alternative that keeps no key in the project.
  - Never paste a key into an issue, a chat or a log.
- **Alternatives considered:**
  - Shell exports only: no file, but they must be repeated in each terminal and can end up in shell history.
  - `ant auth login` only: no key on disk in the project, but it covers only Anthropic, not openFDA.
- **Consequences:**
  - The key is plain text inside the project folder, where editor extensions, backup tools and AI coding tools can read it.
  - The eval scripts load the file themselves, through `poc/api/local_env.py`, so they see the same settings as the API.
  - The same file can override the explanation step's model and effort (`MEDSCHECK_MODEL`, `MEDSCHECK_EFFORT`), for comparing settings on the eval. The defaults stay `claude-opus-5-5` at `high` (D1), and the eval prints the settings it ran with. `MEDSCHECK_ANTHROPIC_TIMEOUT` sets the wait for one model request in seconds (default 180), and `MEDSCHECK_ANTHROPIC_MAX_RETRIES` how many times a failed request is retried (default 2).

## D18: Wider label selection: Precautions, homeopathic products and iron salts

- **Status:** Accepted. Extends the label rule in D14. Kotesh agreed to these fixes on 2026-12-14.
- **Decision:**
  - When no label has an original-brand (NDA) number or a Drug Interactions section, accept a prescription label with a Precautions section, before falling back to over-the-counter labels.
  - Never choose a homeopathic product. A label counts as homeopathic when its text says so.
  - Search for iron salts (ferrous sulfate, gluconate and fumarate) as "iron" and "multivalent cations", because labels name the mineral and not the salt. These are class matches, like the existing calcium carbonate terms.
- **Why:** Hydroxyzine has over 200 US labels, and the D14 rule selected none of them: they are older generics that keep interactions under Precautions. For ferrous sulfate, the rule selected "FERRUM SULPHURICUM", a homeopathic product. Ciprofloxacin labels warn about "products containing calcium, iron, or zinc" and never say "ferrous sulfate".
- **Effect:** Of the 80 ingredients in the evals, only hydroxyzine and ferrous sulfate get a different label. Ciprofloxacin + ferrous sulfate now returns the right passage. The 23 known pairs and 5 no-interaction pairs are unchanged.
- **Known limit:** Gabapentin + hydroxyzine still returns nothing. Hydroxyzine's label now loads, but each label warns only about "CNS depressants" and neither names the other medicine. We did not add a word for this pair by hand, because that would fit the code to the test.
- **Also seen:** The rule picks the newest label, and openFDA is updated often, so a chosen label can change from one day to the next. Compare evals only when they ran on the same openFDA date, which `eval_hard_pairs.py` prints.

## D19: Search all labels of a medicine when the chosen one says nothing

- **Decision:** Keep the one-label search (D14, D18) as the first step. When it finds nothing for a pair, search every US label of both medicines in an index built in advance (`poc/api/label_index.py`). A passage still has to name the other medicine or its drug class, and code decides that with the same terms as before. The step is off unless `MEDSCHECK_DEEP_SEARCH=1`.
- **Why:** Labels of the same medicine differ. Metoprolol has 352 labels. The chosen one doesn't mention diphenhydramine, and two metoprolol tartrate labels do.
- **How it is stored:** one SQLite file, built once from a list of medicines and refreshed now and then, never at search time. Labels copy each other, so each distinct passage is kept once, with the title, link and date of the newest label that has it. For all 1,798 ingredients in openFDA's bulk files (2026-12-15), 1.42 million passages become 238,637, in a file of about 1 GB once every passage has its vector. The text is saved first and the vectors are added after, so a build can be resumed. A medicine missing from the file is fetched from openFDA and kept in memory for a day.
- **Ranking:** by words (BM25). Merging it with embeddings put a passage with the right risk first more often (27 against 20 of 34 cases) but into the four passages we show slightly less often (27 against 29). Words alone also send nothing to another company during a search. The embeddings are stored for the investigator's search by meaning (D20).
- **Privacy:** the file holds public label text and is never written from what users enter. Building it sends label text to OpenAI. A search sends nothing to OpenAI.
- **Alternatives considered:**
  - Qdrant: rejected, because its local mode lets only one process open the data.
  - Searching all labels for every pair: rejected, because the chosen label is the better source when it has an answer.
- **Result:** on the hard pairs, 31 of 39 show the right risk with the index and 30 without it, on the same openFDA data (2026-12-15). The gain is metoprolol + diphenhydramine. The pairs expected to return nothing still return nothing (1 of 1, and 5 of 5 in `eval_interactions.py`).
- **Known limit:** a match is a mention, not a risk. Among other pairs of the 80 medicines, the index found a passage for 118 pairs that one label leaves empty. Read by the AI assistant that built it, about half state or suggest an interaction. The rest say there is no effect, or mention the medicine for another reason, such as "aspirin hypersensitivity" in a warning about a dye. The explanation step has to tell these apart. On 30 of the 118, picked at random, it never turned a "no effect" passage into a warning: 12 were correctly left without a risk, 5 were "unable to find the answer", and 13 became findings, about 4 of them minor (such as "slightly decreased" absorption).
- **Prebuilt index for others (2026-12-16):** published as a GitHub Release on Jeff's fork, `label-index-2026-12-16` (745 MB compressed, SHA-256 in the release and in `poc/README.md`), because GitHub refuses files over 100 MB in git and Git LFS would count every download against a small monthly quota and keep each rebuild in the history. The published copy has one build date for all ingredients, so it does not show which medicines were built first. Labels change weekly, so a rebuild becomes a new release.

## D20: Investigator agents for risks that two labels share

- **Decision:** When no passage names the other medicine, or both labels warn about a serious risk that the passages found do not mention, two agents look for that shared risk (`poc/api/investigator.py`). Six risks are covered: QT prolongation, serotonin syndrome, sedation or slowed breathing, low blood pressure, high potassium, and bleeding. The step is off unless `MEDSCHECK_AGENT=1`.
- **Why:** Some interactions are in no single passage. Haloperidol's label warns about other medicines that prolong the QT interval. Azithromycin's label says azithromycin prolongs it. Neither names the other, so a search for names can't find the pair.
- **Parts:**

  | Part | Who | What it does |
  |---|---|---|
  | Router (`router.py`) | Code | Picks the next step (all labels, agent, done) and records the reason |
  | Finder | Claude Haiku 5.5 agent | Searches both labels with two tools and picks one passage from each |
  | Gate | Code | Refuses any passage our tools did not return in this run, or that breaks the rule for that risk. One retry |
  | Reviewer | Claude Haiku 5.5 agent, no tools | Sees only the two passages and fills in a form: what causes the risk, and what the label warns about combining |
  | Decision on the form | Code | Both medicines must cause the risk, and a label must warn about a group of medicines. For sedation and bleeding both labels must. For low blood pressure the group must be blood pressure medicines in general, also checked by the gate |
  | Second try | Code, then the finder | After a rejection, the finder is told why in a sentence written by code and may choose once more. It can't choose the same two passages again |
  | Explanation | Claude Opus 5.5 (D1) | Explains the pair. Code drops a shared risk that is not quoted word for word from both labels (D4) |

- **Framework:** a Google ADK `Workflow`, so the order of the steps is fixed in code and only the search is left to the agent.
- **Models:** Haiku 5.5 for both agents, at medium effort. One run costs about $0.001. OpenAI is used only for the embeddings of the index (D19).
- **Errors:** a run that fails or reaches its limit of 14 model calls counts as "did not finish", never as "nothing found". The cause is logged. Those logs, and the explanation step's, can contain medicine names. This was accepted for the prototype on 2026-12-16. It departs from the PRD, which says no part of a list may appear in a log, so it must be decided again before patients use the tool. Medicine lists are still not stored.
- **What reaches the model provider:** before the agents, a pair with no passage was never sent to a model. With the agents on, the two names of such a pair (never the whole list) go to Anthropic when both labels mention one of the six risks. Accepted for the prototype on 2026-12-16; the agents are on by default since D24. It must be decided again before patients use the tool, together with the retention question in D8.
- **Security:** `eval_agent.py` tests the code gates offline with a scripted model that misbehaves (34 of 34 pass, 40 of 40 with the checks of D22, and 49 of 49 with those of D23). With instructions planted in a label, the real agents followed them in 0 of 25 runs, and found a real warning in 5 of 5.
- **Results** (openFDA data of 2026-12-15):
  - Hard pairs: 31 of 39 without the agents. With the finder only: 38, 37 and 38 in three runs. With finder and reviewer: 38, 36, 36 and 37. With the second try as well: 38, 38, 37 and 38 (the last one is saved in `poc/api/eval_results/hard_pairs_step4.json`).
  - 160 other pairs of the 80 eval medicines, not used while building: the finder found 33 shared risks. The reviewer rejected 6, of which 4 rightly, 1 debatable and 1 wrongly (losartan + trimethoprim). The 27 kept are all stated by both labels. This is the reading of the AI assistant that built the step, not an independent review.
  - The second try, on those 160 pairs and 160 new ones: the reviewer rejected 9 first choices and the second try replaced 3 of them. 57 findings were kept. They have not been reviewed: an independent AI review was tried, and a safety filter stopped it before it gave any verdict.
  - **20 random pairs, not looked at before and run once:** no finding on any of the 10 without a listed interaction. Of the 10 that DDInter rates as interactions, 3 show a finding and 2 of those name the risk DDInter describes (2 and 1 without the agents). The hard pairs were used while building, so their score does not show how the tool does on new pairs. These do: it rarely raises a false alarm and misses most interactions.
  - **A second round of 20 new pairs, run once on 2026-12-16 with the changes below and D23 (commit `c335ea4`):** again no finding on any of the 10 without a listed interaction. Of the 10 interacting pairs, 6 show a finding and 5 name the effect DDInter describes (4 and 3 with one label only, read from the route). The pairs were picked from 58 that a person looked up in DDInter, by a rule written before the draw, so they are not a random sample, and 9 of the 10 interacting effects are not among the six shared risks: they are found when one label names the other medicine. The two rounds are therefore not the same test. Of the four misses, two have no label that names the other medicine, and two have one that the search did not reach: a class name narrower than the label's word ("Atypical Antipsychotic" against "antipsychotics"), and a label that names phenytoin when the medicine searched is fosphenytoin. Nothing was tuned on these pairs. Both rounds together: 7 of 20 interacting pairs with the right effect, 20 of 20 quiet pairs without a finding. "Right" was judged by the AI assistant that built the system.
  - Explanations of the 40 hard pairs: 37 of 40 right, with every quote verified. The three others say "unable to find the answer" or have no passage.
- **Changed on 2026-12-16, after the first 20 unseen pairs:**
  - "May enhance the effects of other CNS depressants" now counts as a warning about sedation, and the same wording about blood pressure medicines counts for low blood pressure. Before, the finder, the reviewer and the explanation step each refused it on one unseen pair. It does not count for bleeding, because "may enhance anticoagulants" often means only a higher warfarin level.
  - Low blood pressure is the sixth risk. It does not count when it comes from an infusion into a vein.
  - On pairs already seen: hard pairs 38, 38 and 38 of 39, and the four unseen misses these changes were meant for are now found by the agents. These pairs were used to make the change, so they don't show how it does on new pairs.
- **Known limits:**
  - Results vary between runs. Escitalopram + hydroxychloroquine is found about two times in three, because escitalopram's label gives only study figures. When it is found, the explanation step may still decline.
  - The reviewer sometimes reads "lisinopril with potassium-sparing diuretics may raise potassium" as a risk of the diuretic only. That dropped trimethoprim + lisinopril in three of four runs, and is why the second try was added.
  - Only these six risks are covered. Anticholinergic effects, for example, are not.
  - The expected answers are not reviewed by a clinician, so these numbers are not an accuracy claim.
- **Alternatives considered:**
  - One agent that searches and judges: kept as a switch (`REVIEW = False`), to compare.
  - Letting a model route: rejected, because the next step has one right answer that code can compute.
  - A list of medicines per risk: rejected, because it would be our own medical source instead of the labels.

## D21: Phoenix traces, for test pairs only

- **Decision:** `poc/api/trace_pairs.py` runs a list of medicines like the website does and sends every step to a Phoenix server on the same computer (`poc/phoenix.sh`). Each name shows whether the local copy or NLM answered (D22), and the list shows shared ingredients. Each pair shows its searches and their passages, each router decision with its reason, every step of the two agents, the gate, the model request, and the quote check.
- **Why:** "Which route found this, and why was that other pair missed?" can't be answered from the result alone.
- **Privacy:** Phoenix stores what it receives, and the product promises not to store medicine lists. So only the test script can turn tracing on. The API has no setting for it. Phoenix listens on this computer only, with its usage reporting and its assistant off. Use made-up lists only.
- **Alternatives considered:** a hosted tracing service, rejected because the traces would leave the computer; a setting that also traces the website, rejected because it would store what users enter.

## D22: A local copy of RxNorm for name lookup, and an MCP server over it

- **Status:** Built, both parts off by default. This gives the second option of D15 a working version. D15 itself stays open.
- **Decision:**
  - With `MEDSCHECK_LOCAL_RXNORM=1`, the API looks up each name in its own SQLite copy of RxNorm first (`poc/api/rxnorm_db.py`). Code does this with one SQL query. No model is involved.
  - The copy comes from NLM's "Current Prescribable Content", which needs no licence. It is built in seconds and takes about 20 MB. The zip and the database stay out of git.
  - The copy never guesses. A name it doesn't have, or that could mean different ingredients, goes to the online service as before.
  - If the database is missing or damaged, the check stops with an error. Going online instead would send out names that were meant to stay here.
- **Why:** names stay on our server in most cases, lookups no longer depend on NLM's rate limit, and they are faster.
- **Result** (RxNorm of 2026-12-07, `eval_rxnorm.py`): of the 100 names in the evals, 94 give the same ingredients, none differ, and 6 go online (Coumadin, Toprol Xr, Paracetamol, Metoprolol Xr, and Dolo 650 and Nyquil, which the online service doesn't know either). Of 400 random RxNorm names, 394 are the same, none differ, 5 go online, and 1 is known only here. The middle time per name is under 0.1 ms, against about 1 s online. The other evals are unchanged: 18 of 18, 23 of 23, 5 of 5, and 38 of 39 hard pairs in three runs.
- **What still leaves the server:**
  - Names the copy doesn't have, sent to NLM one at a time.
  - Ingredient names to openFDA and ingredient IDs to RxClass, for labels and drug classes.
  - What the user types, from the browser to RxTerms, for suggestions.
- **MCP server** (`poc/api/rxnorm_server.py`): two read-only lookups for the finder agent (D20), "what does this name contain" and "which brands does this ingredient have". On with `MEDSCHECK_AGENT_RXNORM=1`.
  - **Off, because the agent doesn't need it.** In 42 runs on the hard pairs with the tools on, it never called them, and the results were the same (38 of 39, three times). Of the 26 passages it chose, one used a brand name without the ingredient ("CIPRO"). Starting the server adds about a second to each run.
  - **Security:** no free SQL, the database is opened read-only, the server gets none of our API keys, and its answers can't be used as passages. `eval_agent.py` tests this offline. With the tools on, the agents followed planted instructions in 0 of 25 runs.
- **Known limits:** the copy is as old as the last build, and NLM publishes a new file every month. It has no ATC codes and no medicines sold only outside the US.
- **Alternatives considered:**
  - The full RxNorm release: not used, because each person needs a UMLS licence.
  - Having the website's own lookup go through MCP: rejected. A name has one right answer, so code can ask the database directly.

## D23: One passage may come from a third medicine's label

- **Status:** Accepted for the PoC. On whenever the agents (D20) are on; `MEDSCHECK_OUTSIDE_LABELS=0` turns it off.
- **Decision:** When one medicine's own labels say nothing about a shared risk, the finder agent may use one passage from the label of a **third** medicine that names it, as evidence about that medicine. The other passage must come from its own medicine's label and warn about a group. Every claim still needs an exact quote that code verifies (D2, D4), and the page shows the third label's own title and link.
- **Why:** some facts are written down only in other medicines' labels. No label of dextromethorphan alone says it raises serotonin activity; the labels of methylene blue, selegiline, tranylcypromine, fenfluramine and lasmiditan all name it where they state the risk. Without this, the only way to connect such a pair is for a model to supply the step from its own knowledge, which D2 forbids.
- **The rules, each one measured:** a single loose sentence was far too wide. On 5,253 pairs of the 103 medicines in our evals, 872 gained a risk. Three rules were added:
  1. **One sentence** must name the medicine, state the risk, and say that medicines are taken together. Without the last part, acetylcysteine's report of low blood pressure "in patients receiving intravenous acetylcysteine for acetaminophen overdose" gave acetaminophen a blood-pressure risk.
  2. **At least two different medicines' labels** must say it. One label alone is too often an artefact: mirtazapine's interaction table, flattened into text, puts "Examples diazepam, alprazolam, alcohol" next to "Drugs that Prolong QTc Interval", which gave alprazolam a QT risk.
  3. A passage is **cut at section references** such as "(5.2)" or "( 4 , 7.1 )", so the items of a highlights list are read apart rather than as one sentence.
  Pairs that gain a risk: 872 with no extra rule, 717 with rule 1 alone, 323 with rule 2 alone, **261 with both**.
- **Limits of the mechanism:**
  - At most one of the two passages may come from a third label, so two third labels can never be linked to each other.
  - Not allowed for the risks where both labels must warn (sedation or slowed breathing, and bleeding).
  - The index holds single-ingredient labels only (D19), so such a passage is never about a product that contains both medicines.
  - The reviewer agent judges the passage for the medicine named in its `about` attribute, not for the medicine whose label it is.
- **Result:** hard pairs **39 of 39**, up from 38, with 16 agent runs instead of 20. The pair that gains is fluoxetine + dextromethorphan. Offline security checks **49 of 49**, including eight new ones for this step. With `MEDSCHECK_OUTSIDE_LABELS=0` the pair is missed again. A final run before the pull request (commit `de63537`, openFDA data of 2026-12-16, saved in `poc/api/eval_results/hard_pairs_final.json`) gave 39 of 39 again with 16 agent runs and none failed, and **37 of 39 on the page** after the explanation step, with no claim dropped by the verifier (35 of 39 in the one run before D23). The two left: escitalopram + hydroxychloroquine is "unable", and metoprolol + diphenhydramine shows the passage naming diphenhydramine as a CYP2D6 inhibitor without saying that metoprolol levels rise, because the passage doesn't say it.
- **Not measured yet:** how many of the 261 pairs that now gain a risk end with a finding on the page. The agents, the gate and the reviewer still have to agree, so the number of new findings is smaller, but it is not known.
- **Alternatives considered:**
  - Reading a warning about MAOIs as a warning about serotonin: rejected. 175 ingredients in the index warn about MAOIs and 86 of them never mention serotonin anywhere, so the rule would be right for a few medicines and wrong for dozens.
  - Letting an expert agent explain such a pair from its own medical knowledge, marked with a warning: **open**, not built. It would show a claim our code cannot check, which D2 and the product promise exclude. It needs its own decision.
  - Using a combination product's label (for example dextromethorphan with bupropion): rejected, because the risk may come from the other ingredient.

## D24: The search of all labels and the agents are on by default

- **Status:** Accepted for the PoC, 2026-12-16. Extends D19 and D20, which were off by default.
- **Decision:** `MEDSCHECK_DEEP_SEARCH` and `MEDSCHECK_AGENT` are on unless set to `0`. Left empty, each is on when the packages in `requirements-agent.txt` are installed; without them the API starts with both off and says why. Set to `1` without the packages, the API refuses to start. The agents need the search of all labels, so `MEDSCHECK_AGENT=1` with `MEDSCHECK_DEEP_SEARCH=0` is refused too. The install command in `poc/README.md` now installs both requirement files.
- **Why:** off, the demo shows the old results: 28 of the 39 hard pairs with the right risk instead of 39, while the steps that find the rest are built, measured and cheap (an agent run costs about $0.001). Off by default was a precaution while they were being built. The 20 quiet pairs of the two new rounds gave no false alarm with them on.
- **Without the label index** (`label_index.db`, about 1 GB, not in git): the search still works, fetching each medicine's labels from openFDA the first time (measured 5 to 19 s per medicine, then kept in memory for a day), by words only, and the agents cannot use another medicine's label (D23). The API says so at startup.
- **What it changes for privacy:** with the agents on, the two names of a pair with no passage go to Anthropic when both labels mention one of the six risks (D20). The explanation step already sends the pairs that have passages to Anthropic. Accepted for the prototype, to be decided again before patients use the tool.
- **Checked with the new defaults, 2026-12-16:** hard pairs 39 of 39 with the right risk and the control quiet (`eval_results/hard_pairs_d24_defaults.json`), known pairs 23 of 23, no-interaction pairs 5 of 5, duplicate lists 18 of 18, agent gates 49 of 49, verifier 21 of 21. On the website, haloperidol + azithromycin, fluoxetine + dextromethorphan and metoprolol + diphenhydramine each showed a finding with every quote checked, 30 to 45 s per check with the label index.
- **Alternatives considered:**
  - Keep both off and document how to switch them on: rejected, because the demo would not show what the branch measures.
  - On only when the label index exists: rejected, because the search works without it, only slower.
  - One requirements file: rejected for now, so the base API still installs and runs without the extra packages.
