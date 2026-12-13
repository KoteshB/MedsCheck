"""Load poc/api/.env, when it exists, into the environment (D17 in docs/design-decisions.md).

Import this first in scripts that run without uvicorn, such as the evals, so they see the same
settings as the API does under `./demo.sh start`. Variables already set in the shell win.
"""

from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).with_name(".env")
LOADED = load_dotenv(ENV_FILE, override=False)
