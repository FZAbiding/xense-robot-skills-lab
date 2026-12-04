"""Truth-assisted fixture and scorer test. Makes no Astra calls."""

import argparse
import json
from pathlib import Path

from gomoku import begin, board_array, rules, threats


def check(version, seed):
    e = begin(version, seed)
    try:
        for turn in range(1, 2 if version == "v3.1" else 4):
            black, white = e.physical()[1]
            b = board_array(black, white)
            candidates = (
                threats(b, 1)
                or threats(b, 2)
                or sorted(
                    [(r, c) for r in range(6, 15) for c in range(6, 15) if b[r - 1][c - 1] == 0],
                    key=lambda rc: sum((x - 10) ** 2 for x in rc),
                )
            )
            r, c = candidates[0]
            e.act(
                dict(
                    op="read",
                    black=list(map(list, black)),
                    white=list(map(list, white)),
                    move=[r, c],
                )
            )
            e.act(dict(op="pick", slot=turn, height_mm=4))
            e.act(dict(op="align", row=r, col=c, height_mm=6))
            e.act(dict(op="release"))
            black, white = e.physical()[1]
            e.act(
                dict(
                    op="confirm",
                    black=list(map(list, black)),
                    white=list(map(list, white)),
                    terminal=bool(rules.winners(board_array(black, white))),
                )
            )
            if e.state == "next":
                e.act(dict(op="next"))
        e.act(dict(op="finish"))
        result = e.score()
        result.pop("physics_samples")
        return dict(seed=seed, **result)
    finally:
        e.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42])
    args = parser.parse_args()
    trials = [check(v, seed) for v in ["v3.1", "v3.2"] for seed in args.seeds]
    args.destination.write_text(json.dumps(dict(scope=__doc__, trials=trials), indent=2) + "\n")
    print([(r["version"], r["seed"], r["success"]) for r in trials])
