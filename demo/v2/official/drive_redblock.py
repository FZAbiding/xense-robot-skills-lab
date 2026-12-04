"""Stepped local-only Isaac grasp trial. Use .venv/bin/python after redblock_launcher.py is ready."""

import argparse
import itertools
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import mujoco as mj
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as R
import zmq

parser = argparse.ArgumentParser()
parser.add_argument("session", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--seed", type=int, default=42)
parser.add_argument("--pitch", type=float, default=65)
parser.add_argument("--side", choices=["right", "left"], default="right")
parser.add_argument("--waist", type=float, default=0.39)
parser.add_argument("--depth", type=float, default=0.165)
parser.add_argument("--z", type=float, default=0.004)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=False)
root = Path(__file__).resolve().parents[3]
robot = (
    root
    / "artifacts/unitree-official/unitree_sim_isaaclab/assets/urdf/g1_d_description/g1_d_with_dex1_1.urdf"
)
xml = ET.parse(robot).getroot()
side = args.side
wrist = side + "_wrist_yaw_link"
# Kinematics only. The simulator retains its full stock USD collisions.
for link_xml in xml.findall("link"):
    for geo in link_xml.findall("visual") + link_xml.findall("collision"):
        link_xml.remove(geo)
model = mj.MjModel.from_xml_string(ET.tostring(xml, encoding="unicode"))
d = mj.MjData(model)
arm = [
    side + "_" + n + "_joint"
    for n in (
        "shoulder_pitch",
        "shoulder_roll",
        "shoulder_yaw",
        "elbow",
        "wrist_roll",
        "wrist_pitch",
        "wrist_yaw",
    )
]
joints = [model.joint(s) for s in arm]
q = [x.qposadr[0] for x in joints]
bounds = np.array([x.range for x in joints]).T
hand = [side + f"_dex1_finger_joint_{j}" for j in (1, 2)]
jaw_offset = np.array([args.depth, 0, 0])
cmd = json.loads((args.session / "command.json").read_text())
sock = zmq.Context.instance().socket(zmq.REQ)
sock.connect("tcp://127.0.0.1:" + cmd[cmd.index("--sim_api_port") + 1])
sock.rcvtimeo = 30000


def request(command, **payload):
    sock.send_json({"id": command, "cmd": command, "args": payload})
    response = sock.recv_json()
    if not response["ok"]:
        raise RuntimeError(response)
    return response["data"]


assert request("manifest")["task"] == "Isaac-PickPlace-RedBlock-G1D-Dex1-Joint"
request("reset", seed=args.seed)
fields = ["objects", "robot", "box_probe", "terminations"]
state = request("get_state", fields=fields)
(args.output / "initial.json").write_text(json.dumps(state, indent=2))


def link(name):
    pose = state["box_probe"]["world_link_pose_xyzw"][name]
    return np.array(pose[:3]), R.from_quat(pose[3:]).as_matrix()


def obj():
    return np.array(state["objects"]["object"]["pos"]) + state["box_probe"]["env_origin_world"]


def jaw_world():
    p, A = link(wrist)
    return p + A @ np.array([args.depth, 0, 0])


def solve(goal, orient):
    for name, x in state["robot"]["joint_pos"].items():
        try:
            d.qpos[model.joint(name).qposadr[0]] = x
        except KeyError:
            pass
    mj.mj_forward(model, d)
    p_ref = d.body(wrist).xpos.copy()
    R_ref = d.body(wrist).xmat.copy().reshape(3, 3)
    p_world, R_world = link(wrist)
    align = R_world @ R_ref.T
    xyz = p_ref + align.T @ (goal - p_world)
    orientation = align.T @ orient

    def residual(x):
        d.qpos[q] = x
        mj.mj_forward(model, d)
        A = d.body(wrist).xmat.reshape(3, 3)
        return np.r_[
            d.body(wrist).xpos + A @ jaw_offset - xyz,
            0.13 * R.from_matrix(A @ orientation.T).as_rotvec(),
        ]

    sol = least_squares(residual, np.clip(d.qpos[q], *bounds), bounds=bounds, max_nfev=40)
    return sol.x


walls = list(state["box_probe"]["world_bounds"].values())
assert len(walls) == 4, walls
by_axis = [
    sorted((x for x in walls if np.argmin(np.subtract(x[1], x[0])[:2]) == i), key=lambda b: b[0][i])
    for i in (0, 1)
]
low = np.array([by_axis[i][0][1][i] for i in (0, 1)])
high = np.array([by_axis[i][1][0][i] for i in (0, 1)])
rim = max(b[1][2] for b in walls)
floor = min(b[0][2] for b in walls)
target = (low + high) / 2
trace = []


def step(phase, targets, n):
    global state
    state = request("step", targets=targets, n=n, fields=fields)["state"]
    trace.append(
        dict(
            phase=phase,
            t=state["status"]["sim_time"],
            episode=state["status"]["episode"]["id"],
            obj=obj().tolist(),
            quat=state["objects"]["object"]["quat_xyzw"],
            jaw=jaw_world().tolist(),
            contacts=state["box_probe"]["object_contact_pairs"],
            q=[state["robot"]["joint_pos"][s] for s in hand],
            targets=targets,
        )
    )
    with (args.output / "trace.jsonl").open("a") as f:
        f.write(json.dumps(trace[-1]) + "\n")


cmds = {name: state["robot"]["joint_pos"][name] for name in arm}
cmds["Yaw_Joint"] = args.waist
cmds.update(dict.fromkeys(hand, 0.041))
step("settle_start", cmds, 55)
start = obj()
pick = start + [0, 0, args.z]
lift = pick + [0, 0, 0.17]
across = np.r_[target, lift[2]]
# Release with the tip safely above the rim. The block drops vertically into the narrow cavity.
drop = np.r_[target, rim + 0.042]
rot = (
    R.from_euler("z", -90, degrees=True).as_matrix()
    @ R.from_euler("y", args.pitch, degrees=True).as_matrix()
)
seq = [
    ("pregrasp", pick + [0, 0.065, 0.09], 0.041, 120),
    ("approach", pick, 0.041, 140),
    ("close", pick, 0, 85),
    ("lift", lift, 0, 140),
    ("transfer", across, 0, 150),
    ("lower", drop, 0, 90),
    ("release", drop, 0.041, 60),
    ("withdraw", drop + [0, 0.08, 0.12], 0.041, 95),
    ("settle", drop + [0, 0.08, 0.12], 0.041, 125),
]
for phase, goal, grip, n in seq:
    prev = jaw_world()
    grip0 = cmds[hand[0]]
    for i in range(5, n + 1, 5):
        f = min(i / (n * 0.76), 1)
        s = f * f * (3 - 2 * f)
        waypoint = prev + (goal - prev) * s
        waypoint += np.clip(waypoint - jaw_world(), -0.016, 0.016) * 0.05
        angles = solve(waypoint, rot)
        cmds = dict(zip(arm, angles))
        cmds["Yaw_Joint"] = args.waist
        cmds.update(dict.fromkeys(hand, grip0 + (grip - grip0) * s))
        step(phase, cmds, 5)
    print(
        phase, "object", obj(), "jaw", jaw_world(), "goal", goal, "jaws", trace[-1]["q"], flush=True
    )
stable = [s for s in trace if s["phase"] == "settle"]
pts = np.array([s["obj"] for s in stable])
corners = np.array(list(itertools.product([-0.03, 0.03], repeat=3)))
finalcorners = R.from_quat(stable[-1]["quat"]).apply(corners) + pts[-1]
report = dict(
    engine="Isaac Lab / PhysX, corrected-wall overlay",
    evaluation_role="baseline_only_privileged_object_pose_in_control",
    runtime_astra_inference=False,
    seed=args.seed,
    side=side,
    controller_grasp_depth_m=args.depth,
    approach_pitch_degrees=args.pitch,
    initial=start.tolist(),
    final=pts[-1].tolist(),
    box_inner_world_xy_m=[low.tolist(), high.tolist()],
    box_rim_world_z_m=rim,
    box_floor_world_z_m=floor,
    final_all_corners_inside=bool(
        np.all((finalcorners[:, :2] > low) & (finalcorners[:, :2] < high))
    ),
    final_bottom_above_floor_m=float(finalcorners[:, 2].min() - floor),
    max_lift_m=float(
        max(s["obj"][2] for s in trace if s["phase"] in ("lift", "transfer")) - start[2]
    ),
    final_jaw_distance_m=float(np.linalg.norm(jaw_world() - obj())),
    settle_duration_s=stable[-1]["t"] - stable[0]["t"],
    settle_axis_range_m=np.ptp(pts, axis=0).tolist(),
    episode_ids=sorted(set(s["episode"] for s in trace)),
    terminal_contact_pairs=stable[-1]["contacts"],
    contact_reporting="PhysX contact found/persist/lost events filtered on Object collider paths.",
)
support = all(
    any("PackingTable" in str(pair) and "TableTop" in str(pair) for pair in row["contacts"])
    for row in stable
)
report["settled_table_support"] = support
report["passed"] = bool(
    report["final_all_corners_inside"]
    and support
    and report["max_lift_m"] > 0.10
    and report["final_jaw_distance_m"] > 0.08
    and report["settle_duration_s"] >= 1
    and max(report["settle_axis_range_m"]) < 0.002
    and len(report["episode_ids"]) == 1
)
(args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
