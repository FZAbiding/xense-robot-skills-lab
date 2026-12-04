"""Offline cross-check of 10 Hz physical trace, source freeze, and video timing receipts."""

import argparse
import json
from pathlib import Path

import numpy as np

COL0, ROW0, PITCH = 0.228, -0.015, 0.014


def coordinate(rc):
    r, c = rc
    return np.array([COL0 + (c - 1) * PITCH, ROW0 - (r - 1) * PITCH])


def summarize(run):
    result = json.loads((run / "result.json").read_text())
    score = result["score"]
    timing = json.loads((run / "timing-audit.json").read_text())
    settings = json.loads((run / "policy-run.json").read_text())
    board = {
        f"old_{color}_{i}": rc
        for color, cells in enumerate(score["initial_board"], 1)
        for i, rc in enumerate(cells)
    }
    phases = []
    for frame in score["physics_samples"]:
        if frame["phase"] == "OPPONENT: white drop and settle":
            continue
        if frame["phase"] == "Approach supply" and (
            not phases or phases[-1][-1]["phase"] != "Approach supply"
        ):
            phases.append([])
        if phases:
            phases[-1].append(frame)
    checks = []
    for turn, frames in zip(score["turns"], phases):
        largest = 0.0
        moved = set()
        references = {k: np.array(frames[0]["stone_positions"][k]) for k in board}
        drift = 0.0
        for f in frames:
            for name, rc in board.items():
                measured = np.array(f["stone_positions"][name])
                error = np.linalg.norm(measured[:2] - coordinate(rc))
                largest = max(largest, error)
                drift = max(drift, float(np.linalg.norm(measured - references[name])))
                if error >= PITCH / 2:
                    moved.add(name)
        checks.append(
            dict(
                turn=turn["turn"],
                sample_count=len(frames),
                max_old_center_grid_error_m=largest,
                max_old_motion_from_first_sample_m=drift,
                old_stones_outside_original_half_pitch=sorted(moved),
                new_stone_error_m=turn["error_m"],
                new_stone_error_grid=turn["error_grid"],
            )
        )
        if turn["physical_new_stone"]:
            board[turn["physical_new_stone"]] = turn["declared_move"]
        for i, event in enumerate(score["opponent_events"]):
            if event["after_black_turn"] == turn["turn"]:
                board["opponent_" + str(i)] = event["white_intersection"]
    return dict(
        run=run.name,
        seed=result["seed"],
        success=score["success"],
        policy_model=result["model"],
        reasoning_effort=result["reasoning_effort"],
        calls=result["calls"],
        usage=result["usage"],
        wait_s=result["decision_seconds"],
        fast_s=timing["fast_seconds"],
        timed_s=timing["timed_seconds"],
        action_packets_identical=timing["action_packet_hashes_match"],
        adapter_sha256=settings["adapter_sha256"],
        turn_audits=checks,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_root", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    runs = [
        summarize(p)
        for p in sorted(args.run_root.glob("gomoku-*"))
        if (p / "timing-audit.json").exists()
    ]
    args.destination.write_text(
        json.dumps(dict(sample_hz=10, run_count=len(runs), runs=runs), indent=2) + "\n"
    )
