# MedsCheck PoC 1 demo

A small, runnable demo for PoC 1, US medicines (see [roadmap.md](../docs/roadmap.md)): React front end, FastAPI API, Uvicorn server. The API looks up each medicine's active ingredients in RxNorm and flags medicines that share an ingredient (roadmap step P2). There are no interaction checks or LLM step yet. Nothing is stored or logged.

To look up ingredients, the API sends each medicine name, one at a time, to NLM's public RxNav and RxTerms services. Names RxNorm doesn't know are reported as not checked.

`medscheck.html` is the original static mockup, kept for reference.

## Run

After the packages are installed (see the commands below), one script starts and stops both servers:

    ./demo.sh start   # open http://localhost:5173; Ctrl+C stops both
    ./demo.sh stop    # or stop them from another terminal

To install and run each server by hand:

API (port 8000):

    cd api
    /opt/anaconda3/bin/python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
    .venv/bin/uvicorn main:app --port 8000 --no-access-log

Web (port 5173, proxies `/api` to the API):

    cd web
    npm install
    npm run dev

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
     "not_checked":["Dolo 650"]}

`strength` is optional and comes back as `null` when omitted. The list must have 2 to 15 medicines, each named once. Anything else, or a medicine with a missing or empty `name`, is rejected with a validation error. If RxNorm can't be reached, the API returns 503 and no partial results.

## Eval

The P2 eval runs labelled medicine lists through the duplicate check and reports precision and recall (see [evals.md](../docs/evals.md)). It calls NLM's services with the synthetic names in the script:

    cd api
    .venv/bin/python eval_duplicates.py

## Links <personal>
https://claude.ai/share/7c016ff6-0fc2-4878-a898-5a7f010f2237

## Out of scope

Interaction checks (P3), the LLM step (P4), drug classes, Indian brand names (PoC 2), authentication, hosting and polish.

## Done when

P2, duplicate ingredients:

- The eval passes all its lists, including combination products, different salts of the same ingredient and names RxNorm doesn't know.
- The page shows each shared ingredient with its RxNorm link, the ingredients checked for each medicine and any medicine not checked.
- An RxNorm outage shows an error and no partial results.

Pre-PoC demo (still holds):

- The API and the React app both run locally.
- A list entered in the browser reaches the API and the response shows on screen.
- The page does not submit fewer than two medicines, and the API rejects an empty name, or a list with fewer than 2 or more than 15 medicines, with a clear error.
- Neither the API nor the server logs the list contents.
