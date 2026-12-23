import hashlib
import json
import os
from pathlib import Path

from ai_sales_agent.adapters.gemini import PROMPT_VERSION, Gemini
from ai_sales_agent.api import Limits

from .runner import cases, run, suite


def test_live():
    limits = Limits.load()
    model = os.environ["GEMINI_MODEL"]
    client = Gemini.live(
        os.environ["GEMINI_API_KEY"], model, limits.timeout, limits.attempts
    )
    folder = Path(".evals")
    folder.mkdir(exist_ok=True)
    path = folder / (hashlib.sha256((model + suite).encode()).hexdigest() + ".json")
    result = run(
        client,
        model,
        PROMPT_VERSION,
        json.loads(path.read_text()) if path.exists() else None,
        schema_version=client.schema_version,
        config_version=client.config_version,
    )
    report = json.dumps(result)
    print(report)
    (folder / "latest.json").write_text(report)
    if result["complete"]:
        path.write_text(report)
    assert result["complete"] and result["passed"] == len(cases)
