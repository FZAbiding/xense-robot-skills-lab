"""Plot sampled native PhysX object poses for a recorded stock cylinder trial."""

import argparse
import json
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle


def plot(run, destination):
    trace = json.loads((run / "trace.json").read_text())
    measurement = json.loads((run / "result.json").read_text())
    position = np.asarray([row["object"]["pos"] for row in trace])
    target = np.asarray(measurement["target"])
    relative_xy = (position[:, :2] - target[:2]) * 1000
    t = np.array([row["t"] for row in trace]) - trace[0]["t"]
    z = (position[:, 2] - measurement["initial"][2]) * 1000
    fig, (map_ax, height_ax) = plt.subplots(
        1, 2, figsize=(9, 3.3), width_ratios=[1, 1.55], layout="constrained"
    )
    map_ax.add_patch(
        Circle(
            (0, 0),
            measurement["target_radius_m"] * 1000,
            fc="#e4f0e9",
            ec="#73a489",
            ls="--",
            label="Target area",
        )
    )
    map_ax.plot(*relative_xy.T, lw=2, color="#155d9d")
    for index, name, marker in [(0, "Start", "o"), (-1, "Release + settle", "x")]:
        map_ax.scatter(*relative_xy[index], label=name, marker=marker, color="#193346", zorder=3)
    map_ax.set(xlabel="X from target (mm)", ylabel="Y from target (mm)", aspect="equal")
    map_ax.legend(loc="best", fontsize=7)
    height_ax.plot(t, z, lw=2.2, color="#155d9d")
    height_ax.axhline(50, ls="--", lw=1, color="#527a66", label="50 mm")
    times = t[[row["phase"] == "settle" for row in trace]]
    height_ax.axvspan(times[0], times[-1], color="#e4f0e9", label="Settling window", zorder=0)
    height_ax.set(xlabel="Elapsed simulation time (s)", ylabel="Cylinder center rise (mm)")
    height_ax.legend(fontsize=8)
    for ax in (map_ax, height_ax):
        ax.grid(alpha=0.18)
        ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(destination, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial_dir", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plot(args.trial_dir, args.output)
