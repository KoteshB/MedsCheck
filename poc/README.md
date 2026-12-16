# MedsCheck PoC 1 demo

A small, runnable demo for PoC 1, US medicines (see [roadmap.md](../docs/roadmap.md)): React front end, FastAPI API, Uvicorn server. The API:

- looks up each medicine's active ingredients in RxNorm and flags medicines that share an ingredient (roadmap step P2);
- for each pair of medicines, finds passages in the US drug labels (openFDA) that name the other medicine or one of its drug classes, with a DailyMed link (P3);
- sends those passages to Claude (`claude-opus-5-5`), which explains them in plain language and must quote the label word for word for every claim. Code checks every quote and source before anything is shown; anything that fails becomes "unable to find the answer" (P4).

The raw passages are also shown, word for word. Nothing is stored. When a model call fails, its cause is logged, and that can include medicine names (D20).

The explanation step needs Anthropic credentials (see "Settings" below). Without them, the page still shows shared ingredients and label passages, and says explanations are unavailable.

By default, the API sends each medicine name, one at a time, to NLM's public RxNav and RxTerms services, and each ingredient name to openFDA and RxClass. Names RxNorm doesn't know are reported as not checked. Chosen labels and drug classes, which are public data, are kept in memory for a day, keyed by RxNorm ingredient ID. Every outside service, with what it receives and its licence, is listed under "External services" in [architecture.md](../docs/architecture.md).

`medscheck.html` is the original static mockup, kept for reference.

## Run

First install the packages (the commands below), put your Anthropic key in `api/.env` (see Settings) and download the label index (see Label index). Then one script starts and stops both servers:

    ./demo.sh start   # open http://localhost:5173; Ctrl+C stops both
    ./demo.sh stop    # or stop them from another terminal

To install and run each server by hand:

API (port 8000):

    cd api
    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-agent.txt
    .venv/bin/uvicorn main:app --port 8000 --no-access-log

Tested with Python 3.13 and 3.15 on macOS.

Web (port 5173, proxies `/api` to the API):

    cd web
    npm install
    npm run dev

### Label index

The search of all labels (D19) is fast with the label index, `api/label_index.db` (983 MB, not in git). Download the prebuilt one, built from openFDA's labels of 2026-12-16. From `api`:

    curl -L -o label_index.db.gz https://github.com/jtamtam/MedsCheck/releases/download/label-index-2026-12-16/label_index.db.gz
    shasum -a 256 label_index.db.gz   # must print 3577270757df50355be9bea2f51186645cce7cfaf8f88c4f98d48a8f9f0f083a
    gunzip label_index.db.gz

Or build it yourself, which also picks up newer labels: download openFDA's label files (`*.json.zip`) from [open.fda.gov](https://open.fda.gov/apis/drug/label/download/), then run `.venv/bin/python label_index.py --all FOLDER`. The vectors need `OPENAI_API_KEY` and cost about $0.35. Without the file everything still works, but the first check of each medicine fetches its labels from openFDA (5 to 20 s), the search uses words only, and the agents can't use another medicine's label (D23). The API says so at startup.

## Call the API

The API can be called from the React web app (above) or directly with curl. With the API running on port 8000:

    curl -X POST http://localhost:8000/api/evaluate \
      -H "Content-Type: application/json" \
      -d '{"medicines":[{"name":"Tylenol"},{"name":"Norco","strength":"5/325 mg"},{"name":"Dolo 650"}]}'

Response (shortened):

    {"status":"checked","count":3,
     "medicines":[{"name":"Tylenol","strength":null,"found":true,"ingredients":[{"name":"acetaminophen","rxcui":"161"}]},
                  {"name":"Norco","strength":"5/325 mg","found":true,"ingredients":[{"name":"acetaminophen","rxcui":"161"},{"name":"hydrocodone","rxcui":"5489"}]},
                  {"name":"Dolo 650","strength":null,"found":false,"ingredients":[]}],
     "duplicates":[{"ingredient":{"name":"acetaminophen","rxcui":"161"},"medicines":["Tylenol","Norco"],
                    "source_url":"https://mor.nlm.nih.gov/RxNav/search?searchBy=RXCUI&searchTerm=161"}],
     "interactions":[{"medicines":["Tylenol","Norco"],"passages":[...],"labels_checked":[...]}],
     "not_checked":["Dolo 650"]}

Each passage has the label text, the section it's from, what it matched (`named` the other ingredient, or a drug `class` of it), and the label's title, DailyMed link and update date. Up to 4 passages are returned per pair, passages naming the medicine first.

`strength` is optional and comes back as `null` when omitted. The list must have 2 to 15 medicines, each named once. Anything else, or a medicine with a missing or empty `name`, is rejected with a validation error. If RxNorm can't be reached, the API returns 503 and no partial results.

## Settings

Settings and keys go in `api/.env` (D17 in [design-decisions.md](../docs/design-decisions.md)). Create it once:

    cd api
    cp .env.example .env

Then fill in what you need. Empty values use the defaults. The file is git-ignored; never commit it.

| Setting | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Key for the explanation step. Billed to your Claude Console organization. Alternative: leave it empty and run `ant auth login` once (install with `brew install anthropics/tap/ant`) |
| `OPENFDA_API_KEY` | none | Optional. Raises openFDA's limit from 1,000 to 120,000 requests a day (free key from open.fda.gov) |
| `MEDSCHECK_DEEP_SEARCH` | on | Searches all labels of both medicines when the chosen ones say nothing (D19, D24). `0` turns it off. On only when the packages in `requirements-agent.txt` are installed; otherwise the API starts with it off and says why. Fast with `label_index.db` (see "Label index" under Run); without it, each medicine's labels are fetched from openFDA the first time (5 to 20 s) |
| `MEDSCHECK_AGENT` | on | Lets two agents look for serious risks that both labels share (D20, D24). `0` turns them off. Needs the search above |
| `MEDSCHECK_LOCAL_RXNORM` | off | `1` looks names up in a local copy of RxNorm first, and asks NLM only for names it doesn't have (D22). Build it once: download `RxNorm_full_prescribe_*.zip` ("Current Prescribable Content", no licence needed) from [NLM](https://www.nlm.nih.gov/research/umls/rxnorm/docs/rxnormfiles.html), then run `.venv/bin/python rxnorm_db.py build FILE.zip` |
| `MEDSCHECK_OUTSIDE_LABELS` | on with the agents | `0` stops the finder from using a passage from a third medicine's label that names one of the two medicines (D23), for before-and-after runs |
| `MEDSCHECK_AGENT_RXNORM` | off | `1` gives the finder agent two RxNorm lookups over MCP (D22). Needs the local copy. It made no difference in our evals |
| `MEDSCHECK_AGENT_MODEL` | `claude-haiku-5-5` | Model for those agents |
| `OPENAI_API_KEY` | none | Only for the vectors of the label index (`label_index.py`). The account needs credits |
| `MEDSCHECK_MODEL` | `claude-opus-5-5` | Model for the explanation step. Change it only to compare settings on the eval |
| `MEDSCHECK_EFFORT` | `high` | Effort: `low`, `medium`, `high`, `xhigh` or `max` |
| `MEDSCHECK_ANTHROPIC_TIMEOUT` | `180` | Seconds to wait for one model request (1 to 3600) |
| `MEDSCHECK_ANTHROPIC_MAX_RETRIES` | `2` | Retries for a failed model request (0 to 10). The longest wait is about timeout × (retries + 1) |

Both `./demo.sh start` and the eval scripts read `api/.env`. A variable already set in your shell wins over the file. A setting with an invalid value stops the API or eval at startup with an error that names it.

## Evals

The evals don't need the website: no server has to be running. Each one is a Python script that calls the API's code directly. Run them from the `api` folder, after installing the packages (see "Run"):

    cd api

| Command | What it checks | Needs | Cost |
|---|---|---|---|
| `.venv/bin/python eval_duplicates.py` | P2: shared ingredients, on 18 labelled lists | Internet | Free |
| `.venv/bin/python eval_rxnorm.py` | D22: the local copy of RxNorm gives the same ingredients as the online service. Add `--random 400` for random names | Internet and the local copy | Free |
| `.venv/bin/python eval_interactions.py` | P3: label passages found for known pairs. Add `-v` to print the passages | Internet | Free |
| `.venv/bin/python eval_hard_pairs.py` | P3: 40 harder pairs, scored on whether the right risk was found and not only any passage. Add `-v` to print the passages, `--save FILE` to keep the results, the search of all labels and the agents run as in the API (D24): set `MEDSCHECK_AGENT=0` or `MEDSCHECK_DEEP_SEARCH=0` to measure without them | Internet and Anthropic credentials | About 2 cents |
| `.venv/bin/python eval_agent.py` | D20: code stops agents that invent passages, skip the search or never finish. Add `--live` to plant instructions in a label and test the real agents | Nothing. `--live`: Anthropic credentials | Free. `--live`: a few cents |
| `.venv/bin/python eval_explanations.py --offline` | P4: the verifier catches fabricated quotes, wrong sources, banned wording and refusals | Nothing | Free |
| `.venv/bin/python eval_explanations.py` | P4: the offline checks, then the model explains every eval pair. Add `-v` to print the explanations | Internet and Anthropic credentials | About $1 to $3 at the default settings |
| `.venv/bin/python eval_explanations.py --hard FILE` | P4: explains the hard pairs saved with `eval_hard_pairs.py --save FILE` | Internet and Anthropic credentials | About $1.60 |
| `.venv/bin/python trace_pairs.py Haloperidol Azithromycin` | Not an eval: sends every step for that list to a local Phoenix page (D21). First run `./phoenix.sh` in `poc/`, then open http://localhost:6006. Made-up lists only: Phoenix stores them. Add `--no-explain` to skip the explanation, or `--hard` for the 40 hard pairs | Internet and Anthropic credentials | About 4 cents. `--hard`: about 2 cents |
| `.venv/bin/python show_request.py Coumadin Advil` | Not an eval: prints exactly what the website would send to the model for that list (settings, system prompt, user message) without sending it. Add `--no-system` to skip the system prompt | Internet | Free |

The scripts send only the synthetic medicine names written in them to NLM, openFDA and (for the last one) Anthropic, never patient data. Each prints a summary at the end and exits with an error code if a check fails. The live P4 run also prints the model, effort and tokens used. If it says the model call failed, check `ANTHROPIC_API_KEY` in `api/.env` or your `ant auth login` sign-in (see [evals.md](../docs/evals.md)).

## Links <personal>
https://claude.ai/share/7c016ff6-0fc2-4878-a898-5a7f010f2237

## Out of scope

The P5 eval set (unanswerable lists, prompt injection, the 50-query exit test), Indian brand names (PoC 2), authentication, hosting and polish.

## Done when

P2, duplicate ingredients:

- The eval passes all its lists, including combination products, different salts of the same ingredient and names RxNorm doesn't know.
- The page shows each shared ingredient with its RxNorm link, the ingredients checked for each medicine and any medicine not checked.
- An RxNorm outage shows an error and no partial results.

P3, interaction lookup:

- The eval finds a passage for every known pair and nothing for the no-interaction pairs.
- The page shows each pair's passages word for word, with the label title, section, DailyMed link and date, and lists the pairs with no label text without calling them safe.

P4, grounded explanation:

- The offline verifier checks pass: fabricated quotes, sources from another pair, unknown IDs, banned wording and refusals are all caught.
- On the live eval, every finding shown has at least one verified quote, and no finding uses banned wording.
- Without credentials or when the model fails, no model output is shown and the code-sourced results still are.

Pre-PoC demo (still holds):

- The API and the React app both run locally.
- A list entered in the browser reaches the API and the response shows on screen.
- The page does not submit fewer than two medicines, and the API rejects an empty name, or a list with fewer than 2 or more than 15 medicines, with a clear error.
- Neither the API nor the server logs the list contents.
