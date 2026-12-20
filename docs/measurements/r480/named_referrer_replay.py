"""Citation focus before and after "an unnamed provision cannot drop a named one" (R480).

    <app-venv-python> -I named_referrer_replay.py <released-benchmark-clone> recorded
    <app-venv-python> -I named_referrer_replay.py <released-benchmark-clone> live

``recorded``: both versions of the pass over every recorded generated answer (the population of
``../r478/citation_rules_replay.py``), with the arguments the route passes, scored with the released
``compute_ref_scores``. ``live``: the ``live_pairs`` answers sent through the route again with live
retrieval, the Stage-2 call returning the recorded text, once per version, so only the pass differs.
Run it with the app's own interpreter: where the route cannot be imported the pass reads no prose, and
an earlier replay reported "0 changed" for that reason alone. This one stops instead.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import types
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
BASE = "c21c951a"
os.environ["REGENOLD_SKIP_DOTENV"] = "1"
sys.path[:0] = [str(Path(sys.argv[1]) / "src"), str(REPO), str(REPO / "docs/measurements/r478"), str(REPO / "docs/measurements/r480")]


def before() -> types.ModuleType:
    source = subprocess.run(["git", "-C", str(REPO), "show", f"{BASE}:app/integrations/regenold/citation_focus.py"],
                            capture_output=True, check=True).stdout.decode("utf-8")
    module = types.ModuleType("citation_focus_before")
    exec(compile(source, "citation_focus_before", "exec"), module.__dict__)  # noqa: S102 — our own file at BASE
    return module


def axes(refs: list[str], key: list[str]) -> tuple[float, float, float]:
    from ref_scoring import compute_ref_scores

    s = compute_ref_scores(refs, [k.lower() for k in key])
    return 100 * s["loose_found_pct"], 100 * s["strict_found_pct"], 100 / (1 + s["strict_extra_pct"])


def report(rows: list[tuple[str, list[str], list[str], list[str]]]) -> None:
    changed = [r for r in rows if r[2] != r[3]]
    print(f"answers {len(rows)} changed {len(changed)}")
    for i, name in enumerate(("loose found", "strict found", "ref conciseness")):
        pairs = [(axes(a, key)[i], axes(b, key)[i]) for _, key, a, b in rows]
        print(f"  {name:16s} {fmean(a for a, _ in pairs):.2f} -> {fmean(b for _, b in pairs):.2f}"
              f"  better {sum(b > a for a, b in pairs)} worse {sum(b < a for a, b in pairs)}")
    for label, key, a, b in changed:
        print("  ", label, "key", key, a, "->", b)


def main() -> None:
    from app.integrations.regenold import citation_focus as after
    from app.routes import regenold as route

    old = before()
    if sys.argv[2] == "recorded":
        import citation_rules_replay as r478

        def run(module, e):
            return module.focus_citations(
                e["refs"], e["question"], e["answer"],
                protected=route._reconcile_protected_set(e["question"], e["answer"], e["refs"], stage2_landed=True),
                described=route._reference_described_in_prose, scenario=bool(route._looks_like_scenario_shape(e["question"])))

        report([(f"row {e['row']}", e["key"], run(old, e), run(after, e)) for e in r478.population()[0]])
        return

    import capture_prompts as capture

    capture._environment(True, [])
    os.chdir(REPO)
    from fastapi.testclient import TestClient

    from app.main import app
    from app.rate_limit import limiter

    limiter.enabled = False
    new_pass, rows = after.focus_citations, []
    with TestClient(app, headers={"X-Regenold-Api-Key": capture.KEY}) as client:
        for path in sorted((Path(__file__).parent / "live_pairs").glob("*.deferred.json")):
            arm, draw = path.name.split(".")[:2]
            os.environ["REGENOLD_LEAD_PROVISION_FULL"] = os.environ["REGENOLD_LONG_ANNEX_TEXT"] = "1" if arm == "on" else "0"
            for e in json.loads(path.read_text(encoding="utf-8")):
                wires = defaultdict(list)
                for name, module_pass in (("old", old.focus_citations), ("new", new_pass)):
                    route._ENGINE_CACHE.clear()
                    with patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag",
                               side_effect=lambda *a, _t=e["candidate_answer"], **k: _t), \
                            patch.object(after, "focus_citations", module_pass), patch.object(route, "_focus_citations", module_pass, create=True):
                        body = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": e["question"]}]).json()
                    wires[name] = body["references"]
                same = "=" if wires["old"] == e["candidate_references"] else f"(live wire was {e['candidate_references']})"
                rows.append((f"{arm}.{draw} row {e['row_index']} {same}", [k.strip() for k in e["references"].split(";")], wires["old"], wires["new"]))
    for arm in ("off", "on"):
        print("ARM", arm)
        report([r for r in rows if r[0].startswith(arm + ".")])


if __name__ == "__main__":
    main()
