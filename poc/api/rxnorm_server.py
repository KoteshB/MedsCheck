"""A read-only MCP server over the local RxNorm copy, for the finder agent (D22).

A label may use a brand name only: "CIPRO may prolong the QT interval" is about ciprofloxacin. With
these two tools the agent can check what a name contains, instead of relying on its memory. Off
unless MEDSCHECK_AGENT_RXNORM=1, because the labels in our evals almost never need it.

The tools are narrow on purpose. There is no free SQL, and the database is opened read-only in
rxnorm_db.py, so a label with planted instructions can't make the agent change or list the data.
The website's own name lookup does not use this server: code calls rxnorm_db.find() directly.

The agent starts it over stdio (investigator.py). To check that it starts: .venv/bin/python rxnorm_server.py
"""

from mcp.server.mcpserver import MCPServer

import rxnorm_db

MAX_BRANDS = 40
MAX_NAME = 200

mcp = MCPServer("rxnorm")


@mcp.tool()
def find_ingredient(name: str) -> dict:
    """Find the active ingredients behind a medicine name, for example a brand name in a label.

    Args:
        name: one medicine name, such as "Toprol".
    """
    found = rxnorm_db.find(name) if 0 < len(name) <= MAX_NAME else None
    if not found:
        return {"ingredients": [], "note": "Not known, or not certain. Do not guess what this name is."}
    return {"ingredients": [i["name"] for i in found]}


@mcp.tool()
def list_brand_names(ingredient: str) -> dict:
    """List the US brand names of one ingredient, to recognise them in a label or search for them.

    Args:
        ingredient: one ingredient name, such as "metoprolol".
    """
    found = rxnorm_db.find(ingredient) if 0 < len(ingredient) <= MAX_NAME else None
    if not found or len(found) != 1:
        return {"brands": [], "note": "Give the name of one single ingredient."}
    all_brands = rxnorm_db.brands(found[0]["rxcui"])
    return {"ingredient": found[0]["name"],
            "brands": [b["brand"] for b in all_brands if b["alone"]][:MAX_BRANDS],
            "brands_with_other_ingredients_too": [b["brand"] for b in all_brands if not b["alone"]][:MAX_BRANDS]}


if __name__ == "__main__":
    mcp.run(transport="stdio")
