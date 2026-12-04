"""Assess recorded stock simulation poses (rounded to 0.1 mm by sim_api)."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation


def assess(rows, seed):
    initial_pose = rows[0]["object"]
    initial = np.array(initial_pose["pos"])
    orientation = Rotation.from_quat(rows[0]["root"]["quat_xyzw"])
    target = initial + orientation.apply([-0.025, -0.1, 0])
    lift = [r for r in rows if r["phase"] in ("lift", "transfer")]
    table_z = 0.794051338865205

    def bottom(row):
        pose = row["object"]
        axis = Rotation.from_quat(pose["quat_xyzw"]).apply([0, 0, 1])
        return pose["pos"][2] - 0.175 * abs(axis[2]) - 0.018 * np.linalg.norm(axis[:2])

    last = rows[-1]
    final = np.array(last["object"]["pos"])
    settle = [r for r in rows if r["phase"] == "settle" and last["t"] - r["t"] <= 1.0001]
    points = np.array([r["object"]["pos"] for r in settle])
    rotations = Rotation.from_quat([r["object"]["quat_xyzw"] for r in settle])
    dt = np.diff([r["t"] for r in settle])
    linear = np.linalg.norm(np.diff(points, axis=0), axis=1) / dt
    angular = (rotations[1:] * rotations[:-1].inv()).magnitude() / dt
    max_lift = max(bottom(r) - table_z for r in lift)
    error = np.linalg.norm((final - target)[:2])
    gap = np.linalg.norm(np.array(last["fk_grip_world"]) - final)
    floor_error = max(abs(bottom(r) - table_z) for r in settle)
    ids = sorted(set(r["episode"] for r in rows))
    tilt = np.rad2deg(np.arccos(np.clip(rotations[-1].apply([0, 0, 1])[2], -1, 1)))
    close_q = next(r["finger_q"] for r in reversed(rows) if r["phase"] == "close")
    checks = dict(
        lift=max_lift >= 0.05,
        target=error <= 0.05,
        stable_window=dt.sum() >= 0.999 and linear.max() < 0.005 and angular.max() < 0.05,
        support_height=floor_error < 0.001,
        open_and_withdrawn=min(last["finger_q"]) > 0.038 and gap > 0.09,
        single_episode=len(ids) == 1,
    )
    return dict(
        seed=seed,
        success=all(checks.values()),
        checks={k: bool(v) for k, v in checks.items()},
        initial=initial.tolist(),
        final=final.tolist(),
        target=target.tolist(),
        target_reference="Measured cylinder after initial settling, displaced (-25, -100) mm in pre-motion base XY.",
        target_radius_m=0.05,
        final_target_xy_error_m=error,
        maximum_bottom_lift_m=max_lift,
        maximum_center_lift_m=max(r["object"]["pos"][2] for r in lift) - initial[2],
        settle_observation_s=round(
            last["t"] - next(r["t"] for r in rows if r["phase"] == "settle"), 3
        ),
        measured_settle_duration_s=round(dt.sum(), 3),
        final_window_position_range_m=np.ptp(points, axis=0).tolist(),
        max_window_linear_speed_m_s=linear.max(),
        max_window_angular_speed_rad_s=angular.max(),
        final_axis_tilt_deg=tilt,
        max_window_bottom_table_error_m=floor_error,
        final_fk_grip_center_separation_m=gap,
        closed_finger_joint_positions_m=close_q,
        final_finger_joint_positions_m=last["finger_q"],
        episode_ids=ids,
        contact_reporting="Stock API exposes poses and joint states. Table support is inferred from bottom height and stability. Finger closure under load and free-object motion are indirect evidence of grip.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("published", type=Path)
    parser.add_argument("--seed", required=True, type=int)
    args = parser.parse_args()
    rows = json.loads((args.run / "trace.json").read_text())
    result = assess(rows, args.seed)
    args.published.mkdir(exist_ok=True, parents=True)
    keys = ["t", "phase", "object", "root", "fk_grip_world", "finger_q", "episode"]
    (args.published / "trace.json").write_text(
        json.dumps([{k: r[k] for k in keys} for r in rows], separators=(",", ":")) + "\n"
    )
    (args.published / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        args.published,
        result["success"],
        result["maximum_bottom_lift_m"],
        result["final_target_xy_error_m"],
        result["max_window_linear_speed_m_s"],
        result["final_axis_tilt_deg"],
    )
