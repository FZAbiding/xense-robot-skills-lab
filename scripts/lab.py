"""Run an experiment against an immutable Unitree dependency checkout."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "src/skills_lab"
COMMANDS = {"run": LAB / "closed_loop/run.py", "check-skills": LAB / "check_upstream.py",
            "smoke": LAB / "smoke.py", "videos": LAB / "closed_loop/videos.py"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    source = Path(os.environ.get("UNITREE_SKILLS_ROOT", ROOT / ".deps/unitree_robotskills")).resolve()
    pin = json.loads((ROOT / "manifests/dependencies.json").read_text())["unitree_robotskills"]["commit"]
    version = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    if version != pin or subprocess.check_output(["git", "-C", source, "status", "--porcelain"]):
        parser.error("UNITREE_SKILLS_ROOT must be a clean checkout of " + pin)
    with tempfile.TemporaryDirectory(prefix="skills-lab-") as tmp:
        sandbox = Path(tmp)
        if args.command == "check-skills":
            # Some upstream tests write setup state alongside the code.
            shutil.copytree(source / "skills", sandbox / "unitree_gpt6")
            (sandbox / "skills").symlink_to(sandbox / "unitree_gpt6", target_is_directory=True)
            shutil.copy2(source / "pyproject.toml", sandbox / "pyproject.toml")
            upstream = sandbox
        else:
            upstream = source
            (sandbox / "unitree_gpt6").symlink_to(upstream / "skills", target_is_directory=True)
        env = dict(os.environ, UNITREE_SKILLS_ROOT=str(upstream), PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH=os.pathsep.join(map(str, (sandbox, upstream, LAB / "closed_loop", LAB))))
        env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
        dds = Path(sys.prefix) / "cyclonedds"
        if dds.is_dir():
            env.setdefault("CYCLONEDDS_HOME", str(dds))
        return subprocess.call([sys.executable, str(COMMANDS[args.command]), *args.args], cwd=ROOT, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
