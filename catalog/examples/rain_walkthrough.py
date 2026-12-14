"""Find rain, inspect it, add it to Wait for Me's lake as a verified project edit, and
explain why After the Rain's paper boat rejects it.

    python catalog/examples/rain_walkthrough.py

Every step goes through `query()`, the same JSON path Studio and the AI assistant use.
The package and both films are the real starter data; aetherlib verifies and composes them.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from aether_catalog import REPO, apply_edit, lib, load, query  # noqa: E402

catalog = load(REPO)
wait = json.loads((REPO / "fixtures" / "wait-for-me.json").read_text())
after = json.loads((REPO / "fixtures" / "after-the-rain.json").read_text())


def step(title, req, show=None):
    out = query(catalog, req)
    req = {k: (v.get("title") if k == "project" else v) for k, v in req.items()}
    print(f"## {title}\nrequest:  {json.dumps(req)}\nresponse: {json.dumps(show(out) if show else out, indent=2)}\n")
    return out


step("0. verified package", {"op": "package"})
step("1. find rain", {"op": "search", "text": "rain"})
step("2. show controls, version, dependencies, provenance, preview, cost",
     {"op": "show", "id": "rain-rings.effect"},
     lambda e: {k: e[k] for k in ("id", "version", "digest", "attach", "transitive_dependencies",
                                  "credits", "license", "preview", "preview_cost")} | {"controls": list(e["controls"])})
added = step("3. add rain to Wait for Me's lake as a project edit",
             {"op": "apply", "id": "rain-rings.effect", "project": wait, "attach": {"surface": "lake"},
              "preset": "rain-rings.passing-shower", "controls": {"strength_m": 0.006}})
step("4. explain why After the Rain's paper boat rejects it",
     {"op": "check", "id": "rain-rings.effect", "project": after, "attach": {"surface": "boat"}})

composed = lib.compose(apply_edit(wait, added["edit"]), catalog.pkg)  # pinned: the new lock must hold
hook = next(line for line in composed["metal"].splitlines() if line.startswith("float surface_disturbance") and "{" in line)
print(f"## 5. the edited Wait for Me composes against its new pin\n{hook}")
