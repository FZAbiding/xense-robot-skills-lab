"""Fetch pinned upstream sources. Supply --robot to also fetch G1-D meshes for the smoke test."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PINS = json.loads((ROOT / "manifests/dependencies.json").read_text())


def checkout(name, path, sparse=None, source=None):
    pin = PINS[name]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--filter=blob:none", "--no-checkout", source or pin["url"], path], check=True)
        if sparse:
            subprocess.run(["git", "-C", path, "sparse-checkout", "set", sparse], check=True)
        subprocess.run(["git", "-C", path, "checkout", "--detach", pin["commit"]], check=True)
    actual = subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip()
    if actual != pin["commit"]:
        raise ValueError(f"{path} is at {actual}, expected {pin['commit']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--robot", action="store_true")
    parser.add_argument("--checks", action="store_true", help="fetch the marker-sorting arm description")
    parser.add_argument("--xense-source", dest="source", type=Path, help="Local xense-robot-skills source checkout")
    parser.add_argument("--site-only", dest="siteOnly", action="store_true", help="Fetch only the public video source")
    args = parser.parse_args()
    checkout("unitree_robotskills", ROOT / ".deps/unitree_robotskills")
    if not args.siteOnly and PINS.get("xense-robot-skills", {}).get("commit"):
        checkout("xense-robot-skills", ROOT / ".deps/xense-robot-skills", source=args.source)
    if args.robot:
        assets = ROOT / "artifacts/unitree-official"
        checkout("unitree_ros", assets / "unitree_ros", "robots/g1_d_description")
        target = assets / "g1d-dex1-preview.xml"
        if not target.exists():
            shutil.copy2(ROOT / "experiments/v1/g1d-dex1-preview.xml", target)
    if args.checks:
        checkout("r1-7a_sdk", ROOT / ".deps/r1-7a_sdk", "urdf")
