"""Render a plate-side still after verifying the archived Astra action replay."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
import sandwich


def render(run):
    result = json.loads((run / "result.json").read_text())
    if result["version"] != "v2.6":
        raise ValueError("Expected a v2.6 recording")
    episode = sandwich.begin(result["version"], result["seed"])
    try:
        for step in json.loads((run / "steps.json").read_text()):
            if step.get("rejected"):
                raise ValueError("Inspection replay requires a recording without rejected actions")
            episode.act(step["action"])
        trace = json.loads(json.dumps(episode.score()["physics_truth_trace"]))
        if trace != result["score"]["physics_truth_trace"]:
            raise ValueError("Replay diverged from archived physics samples")
        layers = ("plate", "bottom_bread", "lettuce", "top_bread")
        forces = {}
        for lower, upper in zip(layers, layers[1:]):
            total = 0.0
            for index, contact in enumerate(episode.d.contact):
                names = {episode.m.geom(contact.geom1).name, episode.m.geom(contact.geom2).name}
                if names == {lower, upper}:
                    wrench = np.zeros(6)
                    sandwich.mj.mj_contactForce(episode.m, episode.d, index, wrench)
                    total += wrench[0]
            forces[f"{lower}/{upper}"] = float(total)
        cam = sandwich.mj.MjvCamera()
        cam.lookat[:] = [.394, -.101, sandwich.TABLE + .025]
        cam.azimuth, cam.elevation, cam.distance = 135, -12, .23
        episode.renderer.update_scene(episode.d, camera=cam)
        Image.fromarray(episode.renderer.render()).save(run / "plate-side.png")
        (run / "plate-inspection.json").write_text(json.dumps({
            "method": "Reapply recorded actions, compare every archived physics sample, then render a fixed side camera.",
            "matched_physics_samples": len(trace),
            "terminal_contact_normal_forces_N": forces,
        }, indent=2) + "\n")
    finally:
        episode.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    render(parser.parse_args().run)
