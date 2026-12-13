# RxNorm and Drug-to-Drug Interaction (DDI) Information

## Does RxNorm provide drug-to-drug interaction details?

**No. RxNorm does not provide comprehensive drug-to-drug interaction
(DDI) information directly.**

RxNorm, maintained by the U.S. National Library of Medicine (NLM),
primarily provides standardized medication terminology. It helps
applications identify medications consistently, regardless of brand
names, generic names, strengths, or dosage forms.

RxNorm is still very useful for building a drug-interaction checking
application because it provides standardized identifiers called
**RxCUIs**.

## What RxNorm provides

  Capability                            RxNorm
  ------------------------------------- --------
  Standardized drug names               Yes
  Brand and generic mapping             Yes
  Drug ingredients                      Yes
  Strength and dosage form              Yes
  RxCUI identifiers                     Yes
  Drug-drug interaction severity        No
  Interaction explanations              No
  Clinical management recommendations   No

## RxNav's historical DDI functionality

The NLM's RxNav application previously provided a Drug-Drug Interaction
API, using data sources that included:

-   DrugBank interaction data.
-   ONC's high-priority drug interaction list.
-   CredibleMeds data for QT prolongation risks.

**Important:** NLM discontinued the RxNav DDI API on January 2, 2024. Do
not build a new application expecting that API to be available.

References: - [RxNav
FAQ](https://www.nlm.nih.gov/research/umls/rxnav/) - [RxNorm technical
overview](https://www.nlm.nih.gov/research/umls/rxnorm/)

## Recommended architecture for MedsCheck

Use a two-layer medication-identification and interaction-checking
approach, followed by an explanation layer.

![Flowchart: user enters medication names, then Layer 1 (RxNorm) normalizes them, then Layer 2 (DDI knowledge base) checks interactions, then an LLM explains the results](ddi-architecture-flow.svg)

<details>
<summary>Text version of the flowchart</summary>

1.  **User enters medication names**: Example: Aspirin, Warfarin
2.  **Layer 1: RxNorm**: Normalize drug names → Identify RxCUIs →
    Resolve ingredients
3.  **Layer 2: DDI Knowledge Base**: Check interactions, severity,
    mechanisms and clinical evidence
4.  **LLM-powered explanation**: Explain risks, symptoms to watch for
    and questions for a pharmacist

Flow: step 1 → step 2 → step 3 → step 4.

</details>

The LLM should explain sourced results, not independently invent or
determine clinical interactions.

## DDI data sources to investigate

| Source | Potential use | Considerations |
| --- | --- | --- |
| [DrugBank](https://go.drugbank.com/) | Drug and interaction information | Review licensing and permitted use |
| [First Databank (FDB)](https://www.fdbhealth.com/) | Commercial drug knowledge and interaction checking | Commercial licensing |
| [Micromedex](https://www.micromedexsolutions.com/) | Clinical drug reference and interaction information | Commercial licensing |
| [DailyMed](https://dailymed.nlm.nih.gov/) | US medication labeling, including drug-interaction sections | Label information is not a complete, normalized DDI engine |
| [ONC high-priority drug-drug interaction resources](https://www.healthit.gov/) | High-priority interaction reference material | Check current availability, scope, and reuse terms |

## Recommendation

For MedsCheck:

-   Use **RxNorm** for medication identification and normalization.
-   Use **DrugBank or another validated and appropriately licensed DDI
    knowledge base** for interaction detection.
-   Use an **LLM** to explain verified interaction results in accessible
    language.
-   Show the source and relevant evidence for each interaction.
-   Do not claim that a medication combination is safe merely because
    the selected database returns no interaction.

A DDI checker is a clinical decision-support feature. Its data coverage,
update frequency, licensing, validation, and limitations should be made
clear. Users should be directed to a pharmacist or clinician for
personalized medical decisions.

------------------------------------------------------------------------

*Reference note: This document summarizes the distinction between RxNorm
terminology services and dedicated drug-interaction knowledge bases.
Verify current API availability, data coverage, and licensing directly
with each provider before implementation.*
