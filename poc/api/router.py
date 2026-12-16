"""Router: after each search, decide in code what a pair of medicines needs next.

    one label    always first: the chosen label of each medicine (interactions.py)
    all labels   only if one label says nothing (label_index.py, D19)
    agent        for serious risks that both medicines' labels share and no passage found states
                 (investigator.py, D20)
    done         everything else

The decision has one right answer, so no model takes it. Each one is kept with its reason
(result["decisions"]), so an eval or a trace can show why a pair took a route.
"""

from typing import NamedTuple


class Decision(NamedTuple):
    step: str  # "all labels", "agent" or "done"
    reason: str
    risks: dict = {}  # for "agent": {(ingredient id, ingredient id): [risk, ...]}


def after_one_label(passages: list, deep_search: bool) -> Decision | None:
    """None: no search of all labels is needed, so go on to after_search()."""
    if not passages and deep_search:
        return Decision("all labels", "the chosen labels do not mention each other's medicine")
    return None


def after_search(passages: list, id_pairs: list[tuple], ings: dict, records: dict, agent: bool) -> Decision:
    """Does the agent have something to look into?

    Nothing was found: any serious risk that all their labels share. Something was found: only
    risks that both chosen labels warn about and no passage found states for this pair, such as QT
    prolongation when the search found serotonin syndrome.
    """
    if not agent:
        return Decision("done", "the agent is off")
    import investigator  # here, so the API runs without requirements-agent.txt

    risks = {}
    for x, y in id_pairs:
        if not passages:
            shared = investigator.shared_risks(ings[x], ings[y])
        elif records.get(x) and records.get(y):
            shared = [r for r in investigator.shared_risks(ings[x], ings[y], records[x]["passages"], records[y]["passages"])
                      if not any(investigator.covers(r, p) for p in passages)]
        else:
            shared = []
        if shared:
            risks[(x, y)] = shared
    if not risks:
        return Decision("done", "the labels share no serious risk that is still open")
    names = sorted({r for rs in risks.values() for r in rs})
    why = "no passage names the other medicine" if not passages else "the passages found do not mention it"
    return Decision("agent", f"both labels mention {', '.join(names)}, and {why}", risks)
