# MedsCheck pre-PoC demo

A small, runnable demo that comes before the PoC (requirements are at the end of this file): React front end, FastAPI API, Uvicorn server. The API validates the medicine list and echoes it back. There is no drug data, LLM or sourcing yet. Nothing is stored or logged.

`medscheck.html` is the original static mockup, kept for reference.

## Run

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

`strength` is optional and comes back as `null` when omitted. An empty list, or a medicine with a missing or empty `name`, is rejected with a validation error.

## Links <personal>
https://claude.ai/share/7c016ff6-0fc2-4878-a898-5a7f010f2237

## Demo requirements

### Purpose

Show the medicine list flow end to end: a user fills in the list in the browser, the browser sends it to the API, and the API accepts it and replies. There is no drug data, no LLM and no sourcing yet. Those start in the PoC ([roadmap.md](../docs/roadmap.md)).

### Requirements

#### 1. Tech stack

| Layer | Choice |
|---|---|
| API | FastAPI |
| Server | Uvicorn runs the FastAPI app |
| Front end | React |

#### 2. API

One endpoint takes a structured medicine list.

- **Input:** a list of medicines. Each item has:
  - `name`: required, non-empty text.
  - `strength`: optional text, for example "500 mg". It is the amount in each unit, matching the mockup. We do not call it "dosage", which can also mean how much and how often a patient takes it.
- **Validation:** FastAPI request models reject a missing or empty `name` and an empty list, with a clear error.
- **Response (demo):** an acknowledgement that echoes back the validated list and its count. No analysis is done.

Example request body:

```json
{
  "medicines": [
    { "name": "Metformin", "strength": "500 mg" },
    { "name": "Aspirin" }
  ]
}
```

The exact route name and response shape are set when the demo is built. `[ASSUMPTION]`

#### 3. Front end

A React single-page app following the layout in `UX/MedsCheckDashboard.png`:

- A "Your medicine list" editor with a name field and an optional strength field per row.
- Remove a row, and an "Add another medicine" action.
- An "Evaluate medicines" button that sends the list to the API.
- A view that shows the API response, or the error if the request fails.

### Product promises that still apply

- **No data stored:** the API does not save or log medicine lists.
- **Disclaimer:** the page shows the general-information disclaimer from the mockup.

### Out of scope

Drug data, interaction checks, the LLM step, source links, authentication, hosting and polish.

### Done when

- The API and the React app both run locally.
- A list entered in the browser reaches the API and the response shows on screen.
- Invalid input (empty name, empty list) shows a clear error.
- Neither the API nor the server logs the list contents.
