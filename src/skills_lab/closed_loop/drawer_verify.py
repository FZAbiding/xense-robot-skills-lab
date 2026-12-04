"""Reapply the recorded commands in the same seeded fixture and verify RGB and terminal clearance."""

import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image
import numpy as np
from drawer import Episode


def verify(run, seed, extended_handle):
    steps = json.loads((run / "steps.json").read_text())
    ep = Episode(seed, extended_handle=extended_handle)
    compared = []
    pixel_differences = []
    state_differences = []
    try:
        for item in steps:
            image, public = ep.observe()
            original = Image.open(run / item["obs"]).convert("RGB")
            delta = np.asarray(image, dtype=np.int16) - np.asarray(original, dtype=np.int16)
            pixel_differences.append(
                {
                    "pixels": int(np.count_nonzero(np.any(delta, axis=2))),
                    "max_channel_difference": int(np.abs(delta).max()),
                }
            )
            state_differences.append(
                {
                    key: float(np.abs(np.array(public[key]) - np.array(ref)).max())
                    for key, ref in item["proprioception"].items()
                    if public[key] != ref
                }
            )
            compared.append(pixel_differences[-1]["pixels"] == 0 and not state_differences[-1])
            if item["action"] is not None and "rejected" not in item:
                ep.act(item["action"])
        original = Image.open(run / "terminal.png").convert("RGB")
        terminal_delta = np.asarray(ep.observe()[0], dtype=np.int16) - np.asarray(
            original, dtype=np.int16
        )
        terminal_max_difference = int(np.abs(terminal_delta).max())
        terminal_changed_pixels = int(np.count_nonzero(np.any(terminal_delta, axis=2)))
        terminal_equal = terminal_changed_pixels == 0
        metrics = ep.score()
    finally:
        ep.close()
    private_trace = metrics.pop("physics_truth_trace")
    original_trace = json.loads((run / "result.json").read_text())["score"]["physics_truth_trace"]
    trace_equal = len(private_trace) == len(original_trace) and all(
        all(repeat[key] == value for key, value in row.items())
        for repeat, row in zip(private_trace, original_trace)
    )
    rgb_within_one_lsb = all(r["max_channel_difference"] <= 1 for r in pixel_differences)
    return dict(
        method="Deterministic reapplication of the live Astra actions. Private jaw clearance verified against cube and handle at each 2 ms physics step. No inference in this verification.",
        seed=seed,
        recorded_actions_sha256=hashlib.sha256((run / "steps.json").read_bytes()).hexdigest(),
        compared_observations=len(compared),
        all_rgb_and_proprio_equal=all(compared),
        terminal_rgb_equal=terminal_equal,
        all_live_physics_trace_fields_equal=trace_equal,
        all_public_encoders_equal=not any(state_differences),
        all_rgb_within_one_8bit_level=rgb_within_one_lsb and terminal_max_difference <= 1,
        terminal_changed_pixels=terminal_changed_pixels,
        terminal_max_channel_difference=terminal_max_difference,
        per_observation_rgb_differences=pixel_differences,
        per_observation_encoder_differences=state_differences,
        score=metrics,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    results = json.loads((args.run / "result.json").read_text())
    check = verify(args.run, results["seed"], bool(results["score"].get("handle_extension_m", 0.0)))
    (args.run / "withdrawal-check.json").write_text(json.dumps(check, indent=2) + "\n")
    print(json.dumps(check))
    if not (
        check["all_public_encoders_equal"]
        and check["all_live_physics_trace_fields_equal"]
        and check["all_rgb_within_one_8bit_level"]
    ):
        raise SystemExit(1)
