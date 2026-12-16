from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

import explain
import ingredients
import interactions

app = FastAPI(title="MedsCheck PoC 1 API")

# Local dev origins for the Vite server.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


class Medicine(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="Medicine name")
    strength: str | None = Field(default=None, max_length=100, description="e.g. 500 mg")

    model_config = {"str_strip_whitespace": True}


class EvaluateRequest(BaseModel):
    medicines: list[Medicine] = Field(min_length=2, max_length=15)

    @field_validator("medicines")
    @classmethod
    def unique_names(cls, meds: list[Medicine]) -> list[Medicine]:
        names = [m.name.lower() for m in meds]
        if len(set(names)) != len(names):
            raise ValueError("each medicine may appear only once")
        return meds


class Ingredient(BaseModel):
    name: str
    rxcui: str


class CheckedMedicine(Medicine):
    found: bool  # False: RxNorm doesn't know this name, so it was not checked
    ingredients: list[Ingredient]


class Duplicate(BaseModel):
    ingredient: Ingredient
    medicines: list[str]
    source_url: str  # built from our RxNorm ID, never from model output


class Passage(BaseModel):
    label_of: str  # ingredient whose label this passage is from
    mentions: str  # ingredient of the other medicine that the passage names
    # "named": names that ingredient; "class": names one of its drug classes; "shared risk":
    # names neither, but both labels warn about the same risk (D20)
    match: str
    term: str  # the words matched in the passage
    section: str
    text: str
    title: str  # from our label record, never from model output
    url: str
    updated: str | None
    risk: str | None = None  # for "shared risk"
    # For "shared risk": the medicine this passage is evidence about. When it differs from
    # label_of, the passage comes from a third medicine's label that names it (D23).
    about: str | None = None


class PairResult(BaseModel):
    medicines: list[str]
    passages: list[Passage]
    labels_checked: list[str]
    route: str | None = None  # what found the passages: "one label", "all labels" and/or "agent"
    agent_failed: bool = False  # True: the check for shared risks did not finish


class Evidence(BaseModel):
    quote: str  # verified word for word against the passage we sent
    title: str  # from our label record, never from model output
    url: str
    section: str
    updated: str | None


class Explanation(BaseModel):
    medicines: list[str]
    # "finding": a verified explanation; "no_risk_described": the passages mention both but
    # describe no risk; "unable": no verified answer, shown as "unable to find"
    status: str
    explanation: str | None = None
    severity: str | None = None  # only a word a verified quote uses
    questions: list[str] = []
    evidence: list[Evidence] = []
    reason: str | None = None


class EvaluateResponse(BaseModel):
    status: str
    count: int
    medicines: list[CheckedMedicine]
    duplicates: list[Duplicate]
    interactions: list[PairResult]
    explanations: list[Explanation] | None  # None when the model step failed
    explanations_error: str | None
    not_checked: list[str]


# Nothing is stored here: the list lives only for this request. A failed model call logs its
# cause, which can name medicines (D20).
@app.post("/api/evaluate", response_model=EvaluateResponse)
def evaluate(req: EvaluateRequest) -> EvaluateResponse:
    names = [m.name for m in req.medicines]
    try:
        result = ingredients.check(names)
        found = result["ingredients"]
        pairs = interactions.check([{"name": n, "ingredients": found[n]} for n in names if found[n]])
    except ingredients.SourceUnavailable:
        # No partial results: if any lookup fails, nothing is shown.
        raise HTTPException(
            status_code=503,
            detail="Could not reach the drug information sources. No results are shown. Please try again.",
        ) from None

    # The model sees only the passages above. Its answer is verified in code before it is
    # returned (D4). If the call fails, the code-sourced results are still returned, but no
    # model output at all.
    meds = [{"name": n, "ingredients": found[n]} for n in names if found[n]]
    try:
        explained, explain_error = explain.explain(meds, pairs)["pairs"], None
    except explain.ModelUnavailable:
        explained = None
        explain_error = "Plain-language explanations are unavailable right now. The label passages below are shown as written."

    return EvaluateResponse(
        status="checked",
        count=len(req.medicines),
        medicines=[
            CheckedMedicine(name=m.name, strength=m.strength, found=found[m.name] is not None,
                            ingredients=found[m.name] or [])
            for m in req.medicines
        ],
        duplicates=result["duplicates"],
        interactions=pairs,
        explanations=explained,
        explanations_error=explain_error,
        not_checked=result["not_checked"],
    )
