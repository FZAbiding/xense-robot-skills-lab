"""Verify trials against the pre-run freeze and aggregate policy receipts only."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(parent for parent in HERE.parents if (parent / "manifests/dependencies.json").is_file())


def load(path):
    return json.loads(path.read_text())


def summarize():
    freeze = load(HERE / "freeze.json")
    for name, expected in freeze["files_sha256"].items():
        if name.startswith("skills/"):
            import os
            path = Path(os.environ.get("UNITREE_SKILLS_ROOT", ROOT / ".deps/unitree_robotskills")) / name
        elif name.endswith(".py"):
            path = ROOT / "experiments/history" / Path(name).name
        else:
            path = ROOT / name
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if expected != actual:
            raise RuntimeError(f"Frozen input changed: {name}")
    trial_metrics = []
    aggregate = {}
    for folder in sorted((ROOT / "runs").glob("bridge-*")):
        if not (folder / "timing-audit.json").is_file():
            continue
        result = load(folder / "result.json")
        steps = load(folder / "steps.json")
        timing = load(folder / "timing-audit.json")
        setup = load(folder / "policy-run.json")
        score = result["score"]
        receipts = [step["usage"] for step in steps if step.get("usage") is not None]
        assert setup["adapter_sha256"] == freeze["files_sha256"]["demo/closed-loop/bridge.py"]
        assert (
            score["rubric_sha256"]
            == freeze["files_sha256"]["demo/closed-loop/bridge-assets/rubric.json"]
        )
        assert timing["action_packet_hashes_match"]
        assert all(step.get("tool_calls", 0) == 0 for step in steps)
        spent = {k: sum(receipt.get(k, 0) for receipt in receipts) for k in result["usage"]}
        assert spent == result["usage"]
        for k, value in spent.items():
            aggregate[k] = aggregate.get(k, 0) + value
        trial_metrics.append(
            dict(
                directory=folder.name,
                seed=result["seed"],
                stopped=result["stopped"],
                passed=bool(score["passed"] and result["stopped"] == "model_finish"),
                calls=result["calls"],
                model=result["model"],
                reasoning_effort=result.get("reasoning_effort"),
                per_structure=score["geometry_coverage"],
                pooled_coverage=score["pooled_mainline_coverage"],
                per_color_precision=score["pigment_precision"],
                transfer_ink=score["lateral_transfer_ink_samples"],
                dipped=[c["pad"] for c in score["physical_palette_contacts"]],
                parked=score["all_parked_without_contact"],
                decision_seconds=result["decision_seconds"],
                fast_seconds=timing["fast_seconds"],
                timed_seconds=timing["timed_seconds"],
                usage=spent,
                missing_receipts=len(steps) - len(receipts),
            )
        )
    held_out = [t for t in trial_metrics if t["seed"] in freeze["held_out_seeds"]]
    data = dict(
        scope="Completed v3.5 live-policy runs, including failures. Usage counts only the provider receipts from robot decisions.",
        freeze="freeze.json",
        held_out_seeds=freeze["held_out_seeds"],
        held_out_passes=sum(t["passed"] for t in held_out),
        held_out_trials=len(held_out),
        trials=trial_metrics,
        total_usage=aggregate,
    )
    (HERE / "summary.json").write_text(json.dumps(data, indent=2) + "\n")
    return data


if __name__ == "__main__":
    print(json.dumps(summarize(), indent=2))
