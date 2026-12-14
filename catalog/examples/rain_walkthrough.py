"""Find rain, inspect it, apply it to a lake as data, and explain why a paper hull rejects it.

    python catalog/examples/rain_walkthrough.py

Every step goes through `query()`, the same JSON path Studio and the AI assistant use.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from aether_catalog import load, query  # noqa: E402

catalog = load(HERE.parent / "fixtures" / "components")
lake = json.loads((HERE.parent / "fixtures" / "targets" / "lake.json").read_text())
hull = json.loads((HERE.parent / "fixtures" / "targets" / "boat-hull.json").read_text())

steps = [
    ("1. find rain", {"op": "search", "text": "rain"}),
    ("2. show controls, version, dependencies, credits, preview, cost", {"op": "show", "id": "rain-rings"}),
    ("3. apply to the lake as a project edit", {"op": "apply", "id": "rain-rings", "target": lake, "controls": {"strength": 0.5}}),
    ("4. explain why the paper hull rejects it", {"op": "check", "id": "rain-rings", "target": hull}),
]
for title, req in steps:
    print(f"## {title}\nrequest:  {json.dumps(req)}\nresponse: {json.dumps(query(catalog, req), indent=2)}\n")
