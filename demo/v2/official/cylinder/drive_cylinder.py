"""Run on a dedicated stepped Unitree stock task, using only loopback simulation API."""

import argparse
import json
import pathlib
import zmq
from stock_ik import mj, np, R, m, d, n, q, site, solve

parser = argparse.ArgumentParser()
parser.add_argument("session", type=pathlib.Path)
parser.add_argument("out", type=pathlib.Path)
parser.add_argument("--seed", type=int, default=42)
parser.add_argument("--settle-ticks", type=int, default=125)
args = parser.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
cmd = json.loads((args.session / "command.json").read_text())
port = cmd[cmd.index("--sim_api_port") + 1]
sock = zmq.Context.instance().socket(zmq.REQ)
sock.connect(f"tcp://127.0.0.1:{port}")
sock.rcvtimeo = 30000


def req(cmd, **payload):
    sock.send_json(dict(id=cmd, cmd=cmd, args=payload))
    r = sock.recv_json()
    if not r["ok"]:
        raise RuntimeError(r)
    return r["data"]


manifest = req("manifest")
assert manifest["task"] == "Isaac-PickPlace-Cylinder-G1D-Dex1-Joint"
req("reset", seed=args.seed)
state = req("get_state", fields=["objects", "robot"])
trace = []
names = ["left_" + v + "_joint" for v in n]
hand = ["left_dex1_finger_joint_" + str(i) for i in (1, 2)]


def refresh():
    for name, val in state["robot"]["joint_pos"].items():
        try:
            d.qpos[m.joint(name).qposadr] = val
        except KeyError:
            pass
    mj.mj_forward(m, d)
    root = state["robot"]["root_pose"]
    return np.array(root["pos"]), R.from_quat(root["quat_xyzw"]).as_matrix()


def object_pose():
    return np.array(state["objects"]["object"]["pos"])


def move(phase, targets, count):
    global state
    data = req("step", n=count, targets=targets, fields=["objects", "robot"])
    state = data["state"]
    root, axes = refresh()
    trace.append(
        dict(
            t=state["status"]["sim_time"],
            phase=phase,
            episode=state["status"]["episode"]["id"],
            object=state["objects"]["object"],
            root=state["robot"]["root_pose"],
            fk_grip_world=(root + axes @ d.site_xpos[site]).tolist(),
            arm_q=d.qpos[q].tolist(),
            finger_q=[state["robot"]["joint_pos"][s] for s in hand],
            targets=targets,
        )
    )
    (args.out / "trace.json").write_text(json.dumps(trace))
    return data


root, axes = refresh()
qs = d.qpos[q].copy()
cmds = dict(zip(names, qs))
cmds.update(dict.fromkeys(hand, 0.041))
cmds["Yaw_Joint"] = 0.39
move("settle_initial", cmds, 35)
root, axes = refresh()
initial = object_pose()
pick = axes.T @ (initial - root)
pick[2] += 0.065
target_world = initial + axes @ np.array([-0.025, -0.10, 0])
target = pick.copy()
target[:2] += [-0.025, -0.100]
z_lift = 0.083
orient = np.eye(3)
prev = d.site_xpos[site].copy()
retreat = target + [-0.11, 0, 0.01]
seq = [
    ("align", pick + [-0.115, 0, 0], 0.041, 70),
    ("approach", pick, 0.041, 105),
    ("close", pick, 0, 55),
    ("lift", pick + [0, 0, z_lift], 0, 110),
    ("transfer", target + [0, 0, z_lift], 0, 135),
    ("lower", target + [0, 0, 0.003], 0, 115),
    ("release", target + [0, 0, 0.003], 0.041, 65),
    ("withdraw", retreat, 0.041, 80),
    ("settle", retreat, 0.041, args.settle_ticks),
]
for phase, goal, grip, ticks in seq:
    grip0 = cmds[hand[0]]
    for step in range(1, ticks // 5 + 1):
        f = step / (ticks // 5)
        a = f * f * (3 - 2 * f)
        want = prev + (goal - prev) * a
        # Actual joints may differ from drive targets under load. Feedback is limited to 15 mm.
        root, axes = refresh()
        achieved = d.site_xpos[site].copy()
        want += np.clip(want - achieved, -0.015, 0.015) * 0.05
        qs, error = solve(want, qs, orient)
        cmds = dict(zip(names, qs))
        cmds.update(dict.fromkeys(hand, grip0 + (grip - grip0) * a))
        cmds["Yaw_Joint"] = 0.39
        move(phase, cmds, 5)
    prev = goal.copy()
    print(phase, object_pose(), trace[-1]["fk_grip_world"], trace[-1]["finger_q"], flush=True)
final = object_pose()
stable = [s for s in trace if s["phase"] == "settle"]
points = np.array([s["object"]["pos"] for s in stable])
report = dict(
    engine="Isaac Lab stock task",
    seed=args.seed,
    initial=initial.tolist(),
    final=final.tolist(),
    target=target_world.tolist(),
    target_radius_m=0.05,
    maximum_center_lift_m=max(
        t["object"]["pos"][2] for t in trace if t["phase"] in ("lift", "transfer")
    )
    - initial[2],
    final_target_xy_error_m=float(np.linalg.norm((final - target_world)[:2])),
    measured_settle_duration_s=stable[-1]["t"] - stable[0]["t"],
    final_window_position_range_m=np.ptp(points, axis=0).tolist(),
    final_fk_grip_center_separation_m=float(
        np.linalg.norm(np.array(trace[-1]["fk_grip_world"]) - final)
    ),
    episode_ids=sorted(set(t["episode"] for t in trace)),
    contact_reporting="stock API exposes object pose and joint states only",
)
(args.out / "result.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report), flush=True)
