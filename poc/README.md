# MedsCheck pre-PoC demo

A small, runnable demo that comes before the PoC (see [roadmap.md](../docs/roadmap.md)): React front end, FastAPI API, Uvicorn server. The API validates the medicine list and echoes it back. There is no drug data, LLM or sourcing yet. Nothing is stored or logged.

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
      -d '{"medicines":[{"name":"Metformin","strength":"500 mg"},{"name":"Aspirin"}]}'

Response:

    {"status":"received","count":2,"medicines":[{"name":"Metformin","strength":"500 mg"},{"name":"Aspirin","strength":null}]}

`strength` is optional and comes back as `null` when omitted. The list must have 2 to 15 medicines. A list outside that range, or a medicine with a missing or empty `name`, is rejected with a validation error.

## Links <personal>
https://claude.ai/share/7c016ff6-0fc2-4878-a898-5a7f010f2237

## Out of scope

Drug data, interaction checks, the LLM step, source links, authentication, hosting and polish.

## Done when

- The API and the React app both run locally.
- A list entered in the browser reaches the API and the response shows on screen.
- The page does not submit fewer than two medicines, and the API rejects an empty name, or a list with fewer than 2 or more than 15 medicines, with a clear error.
- Neither the API nor the server logs the list contents.
