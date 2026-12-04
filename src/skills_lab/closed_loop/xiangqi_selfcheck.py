"""Offline fixture calibration for seed 42, separate from the live Astra episodes."""

import hashlib
import json
from pathlib import Path

import xiangqi


def check(version, source, target):
    episode = xiangqi.begin(version, 42)
    # This calibration test uses known seed-42 waypoints; the online agent receives only camera frames.
    hand = "right"
    board = {"f0": "K", "d9": "k", "a3": "R", "a5": "p"}
    try:
        episode.act(
            {
                "op": "declare",
                "turn": "red",
                "orientation": "red_near",
                "board": board,
                "from": source,
                "to": target,
                "hand": hand,
            }
        )
        segments = [(target, "discard")] if version == "v3.4" else []
        for pick, place in segments + [(source, target)]:
            episode.act({"op": "pick", "cell": pick, "hand": hand})
            episode.act({"op": "align", "cell": place, "hand": hand})
            episode.act({"op": "release", "hand": hand})
        final = dict(board)
        final[target] = final.pop(source)
        episode.act({"op": "finish", "board": final})
        result = episode.score()
        del result["physics_truth_trace"]
        return result
    finally:
        episode.close()


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[3] / "demo/closed-loop/evidence/xiangqi-offline-selfcheck.json"
    reports = [check("v3.3", "a3", "a0"), check("v3.4", "a3", "a5")]
    out.write_text(
        json.dumps(
            dict(
                seed=42,
                scope="Deterministic offline contact test. No inference.",
                adapter_sha256=hashlib.sha256(Path(xiangqi.__file__).read_bytes()).hexdigest(),
                trials=reports,
            ),
            indent=2,
        )
        + "\n"
    )
    assert all(r["success"] for r in reports)
