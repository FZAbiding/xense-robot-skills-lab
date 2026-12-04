"""Summarize archived live Xiangqi trials and verify source, hand, contact, video and accounting records."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import numpy as np

HERE = Path(__file__).resolve().parent
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def inspect(folder):
    load = lambda n: json.loads((folder / n).read_text())
    result, steps, setup, audit = map(
        load, ("result.json", "steps.json", "policy-run.json", "timing-audit.json")
    )
    score = result["score"]
    decl = next(
        (s.get("action") for s in steps if (s.get("action") or {}).get("op") == "declare"), {}
    )
    first, last = score["physics_truth_trace"][0], score["physics_truth_trace"][-1]
    moved = {code for code, _ in score["bilateral_lift_order"]}
    shifts = {
        code: float(1000 * np.linalg.norm(np.array(first["xyz"][code]) - np.array(xyz)))
        for code, xyz in last["xyz"].items()
        if code not in moved
    }
    live_costs = {k: sum(s.get("usage", {}).get(k, 0) for s in steps) for k in result["usage"]}
    assert live_costs == result["usage"]
    assert setup["adapter_sha256"] == hashlib.sha256((HERE / "xiangqi.py").read_bytes()).hexdigest()
    assert audit["action_packet_hashes_match"]
    for clip in ("fast.webm", "timed.webm"):
        subprocess.run(
            [FFMPEG, "-v", "error", "-i", str(folder / clip), "-f", "null", "-"], check=True
        )
    return dict(
        run=folder.name,
        seed=result["seed"],
        success=score["success"],
        move=score["selected_move"],
        initial_board_read=score["initial_read_correct"],
        final_board_read=score["final_read_correct"],
        side=decl.get("turn"),
        hand=decl.get("hand"),
        correct_hand_for_all_lifts=all(
            h == decl.get("hand") for _, h in score["bilateral_lift_order"]
        )
        and bool(moved),
        verified_bilateral_lifts=score["bilateral_lift_order"],
        capture_in_discard=score["captured_disk_in_discard"],
        both_arms_parked=score["both_arms_parked"],
        final_target_error_mm=score["final_target_error_squares"] * score["cell_pitch_mm"]
        if score["legal_move"]
        else None,
        other_piece_displacements_mm=shifts,
        stable_s=score["stable_s"],
        model=setup["model"],
        reasoning_effort=setup["reasoning_effort"],
        adapter_sha256=setup["adapter_sha256"],
        calls=len(steps),
        inference_seconds=result["decision_seconds"],
        usage=live_costs,
        paired_action_packets_match=True,
        both_videos_decode=True,
    )


def summarize():
    groups = {}
    for version, label in [("v3.3", "move"), ("v3.4", "capture")]:
        rows = [
            inspect(f)
            for f in sorted((HERE.parents[2] / "runs").glob(f"xiangqi-{label}-*"))
            if (f / "result.json").exists()
        ]
        vals = lambda rr: dict(
            attempts=len(rr),
            passed=sum(s["success"] for s in rr),
            calls=sum(s["calls"] for s in rr),
            inference_s=round(sum(s["inference_seconds"] for s in rr), 3),
            usage={
                k: sum(s["usage"].get(k, 0) for s in rr)
                for k in {key for s in rr for key in s["usage"]}
            },
        )
        groups[version] = dict(
            prototype=vals([s for s in rows if s["seed"] == 42]),
            held_out=vals([s for s in rows if s["seed"] != 42]),
            all=vals(rows),
            trials=rows,
        )
    return groups


if __name__ == "__main__":
    result = summarize()
    (HERE.parents[2] / "demo/closed-loop/evidence/xiangqi-online-validation.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    print(json.dumps({k: v["all"] for k, v in result.items()}))
