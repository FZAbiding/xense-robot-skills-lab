"""Run the checkout's offline workflows and refresh the demo dashboard's evidence."""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from paths import ROOT as LAB_ROOT, SKILLS_ROOT as ROOT
RESULTS = LAB_ROOT / "artifacts/upstream-check"
PYTHON = sys.executable


def marker_example():
    """Solve a pose derived from the official model using the marker skill's IK."""
    skill = ROOT / "skills/r17a_marker_sort"
    sys.path.insert(0, str(skill / "src"))
    from ik.kinematics import load_model

    sdk = LAB_ROOT / ".deps/r1-7a_sdk"
    if not (sdk / "urdf/URDF_R1-7A.tar.gz").is_file():
        raise SystemExit("缺少官方模型。请运行 python scripts/deps.py --checks。")
    model = load_model(sdk, "right")
    target_q = (model.lower + model.upper) / 2
    position, rotation, _ = model.forward(target_q)
    result = model.solve(position, rotation, target_q + 0.04)
    print(json.dumps({"target_m": position.tolist(), **result}, indent=2))
    if not result["success"]:
        raise SystemExit(1)


def sandwich_example(output):
    """Use synthetic tool states to exercise SimWorld's pick, place and stack checks."""
    import cv2
    import numpy as np
    from scipy.spatial.transform import Rotation

    skill = ROOT / "skills/r1d_sandwich"
    sys.path.insert(0, str(skill / "src"))
    from robot.simworld import SimWorld

    scene = json.loads((skill / "assets/config/scene.json").read_text())
    world = SimWorld(scene)
    plate = world.objs["plate"]
    support_z = world.top(plate)
    upright_to_flat = Rotation.from_euler("x", 90, degrees=True).as_matrix()

    def sync(position, rotation, opening):
        quat = Rotation.from_matrix(rotation).as_quat()
        tool = {"pos": position.tolist(), "quat_wxyz": [quat[3], *quat[:3]]}
        world.sync({"right": tool}, {"right": {"cmd_opening": opening, "opening": 0.2}})

    for name in ("bread1", "lettuce", "bread2"):
        item = world.objs[name]
        rotation = item["R"]
        position = item["pos"].copy()
        position[2] = world.top(item) - 0.01
        sync(position, rotation, 0.0)
        if world.attached["right"] != name:
            raise RuntimeError(f"模拟抓取失败: {name}")
        grasp_offset = rotation.T @ (item["pos"] - position)
        if item["kind"] == "bread":
            rotation = rotation @ upright_to_flat
        half_height = 0.5 * (np.abs(rotation[2]) @ item["size"])
        center = np.array([*plate["pos"][:2], support_z + half_height + 0.005])
        placement = center - rotation @ grasp_offset
        sync(placement, rotation, 0.8)
        support_z = world.top(item)

    result = world.snapshot()
    print(json.dumps(result, indent=2))
    if not result["success"]["done"]:
        raise SystemExit("模拟堆叠顺序错误")
    if not cv2.imwrite(str(output), world.render()):
        raise OSError(f"Cannot write {output}")


def sandwich_plan():
    """Plan one synthetic waypoint through the same planner used by the skill service."""
    sys.path.insert(0, str(ROOT / "skills/r1d_sandwich/src"))
    from ik.ik_path import Planner
    from service.paths import CONFIG_DIR

    scene = json.loads((CONFIG_DIR / "scene.json").read_text())
    planner = Planner(0.522, 0.0, scene)
    start = planner.rm.nominal_q()
    target = planner.fk(start)["right"]
    target.translation += [0.0, 0.0, 0.01]
    result = planner.plan(start, "right", target)
    print(
        json.dumps(
            {
                "ok": result.ok,
                "reason": result.reason,
                "target_m": target.translation.tolist(),
                "path_points": len(result.path),
                "min_table_gap_m": result.min_table_gap_m,
                "min_clearance_m": result.min_clearance_m,
            },
            indent=2,
        )
    )
    if not result.ok:
        raise SystemExit(1)


def test_command(directory):
    return [PYTHON, "-m", "unittest", "discover", "-s", directory]


def run_case(name, label, steps, work, artifact=None):
    outputs = []
    succeeded = True
    for command, cwd, overrides in steps:
        print(f"[{name}] {shlex.join(command)}", flush=True)
        env = {**os.environ, "TMPDIR": str(work), **overrides}
        try:
            result = subprocess.run(
                command,
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                timeout=360,
            )
            output, code = result.stdout, result.returncode
        except subprocess.TimeoutExpired as error:
            output = (error.stdout or b"").decode(
                errors="replace"
            ) + "\nTimed out after 360 seconds."
            code = 124
        display_dir = cwd.relative_to(ROOT)
        display_command = [f"{key}={value}" for key, value in overrides.items()] + command
        outputs.append(f"[{display_dir}] $ {shlex.join(display_command)}\n{output}\n(exit {code})")
        succeeded = succeeded and code == 0
    log = "\n\n".join(outputs).replace(str(work), "<临时输出目录>").replace(str(ROOT) + "/", "")
    (RESULTS / f"{name}.txt").write_text(log + "\n", encoding="utf-8")
    counts = {
        "tests": sum(int(n) for n in re.findall(r"Ran (\d+) tests? in ", log)),
        "skipped": sum(int(n) for n in re.findall(r"skipped=(\d+)", log)),
    }
    data = {"label": label, "ok": succeeded, **counts}
    if artifact and artifact.is_file():
        image = RESULTS / f"{name}{artifact.suffix}"
        shutil.copyfile(artifact, image)
        data["image"] = image.name
    print(f"[{name}] {'OK' if succeeded else 'FAILED'}", flush=True)
    return data


def run_all():
    RESULTS.mkdir(parents=True, exist_ok=True)
    report = {}
    with TemporaryDirectory(prefix="robotskills-") as tmp:
        work = Path(tmp)

        def step(command, skill=None, **env):
            return command, ROOT / "skills" / skill if skill else ROOT, env

        def record(name, label, steps, artifact=None):
            report[name] = run_case(name, label, steps, work, artifact)

        for name in ("g1d_draw", "r1d_draw"):
            dest = work / name
            draw = [PYTHON, "-m", f"skills.{name}.src.main", "demo-workflow", "--output", str(dest)]
            steps = [step(draw)]
            if name == "r1d_draw":
                model = ROOT / "skills/r1d_chess/assets/models/r1d/r1d.urdf"
                steps.append(
                    step(
                        test_command("skills/r1d_draw/tests") + ["-t", "."],
                        R1D_DRAW_TEST_URDF=str(model),
                    )
                )
            record(name, "完整绘画模拟", steps, dest / "ready/preview.svg")

        record("g1d_gomoku", "模拟一轮与策略测试", [step(test_command("skills/g1d_gomoku/tests"))])
        record(
            "g1d_chess",
            "棋盘、规则与模拟执行测试",
            [
                step([PYTHON, "scripts/verify_package.py"], "g1d_chess"),
                step(test_command("tests"), "g1d_chess"),
            ],
        )
        sdk = "setup/arm-calibration/r1_d/third_party/unitree_sdk2_python"
        record(
            "r1d_chess",
            "棋盘、规则与模拟执行测试",
            [
                step(test_command("tests"), "r1d_chess", PYTHONPATH=f"src:{sdk}"),
            ],
        )
        navigation = [PYTHON, "-m", "skills.g1d_r1d_navigation.src.main"]
        record(
            "g1d_r1d_navigation",
            "无动作航点预览",
            [
                step(navigation + ["--instruction", "home", "--mode", "preview"]),
                step(test_command("skills/g1d_r1d_navigation/tests")),
                step(test_command("skills/g1d_r1d_navigation/common/tests")),
            ],
        )
        sandwich = work / "sandwich.png"
        example = [PYTHON, str(Path(__file__).resolve()), "--example"]
        record(
            "r1d_sandwich",
            "堆叠模拟与路点预演",
            [
                step(example + ["sandwich", "--output", str(sandwich)]),
                step(example + ["sandwich-plan"]),
                step(test_command("skills/r1d_sandwich/tests")),
            ],
            sandwich,
        )
        record(
            "r17a_marker_sort",
            "官方模型的正逆运动学",
            [
                step(example + ["marker"]),
            ],
        )
        record(
            "r17a_bathroom_tidy",
            "工作流、场景与离线测试",
            [
                step(["bash", "skills/r17a_bathroom_tidy/scripts/check.sh"], R1_PY=PYTHON),
            ],
        )

    payload = {"python": sys.version.split()[0], "skills": report}
    js = "window.robotSkillsResults = " + json.dumps(payload, ensure_ascii=False, indent=2) + ";\n"
    (RESULTS / "summary.js").write_text(js, encoding="utf-8")
    return 0 if all(result["ok"] for result in report.values()) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", choices=("marker", "sandwich", "sandwich-plan"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.example == "marker":
        marker_example()
    elif args.example == "sandwich-plan":
        sandwich_plan()
    elif args.example == "sandwich":
        if args.output is None:
            parser.error("--example sandwich requires --output")
        sandwich_example(args.output)
    else:
        sys.exit(run_all())
