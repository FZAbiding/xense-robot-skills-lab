"""Run from repository root with .venv/bin/python demo/v2/manipulation/replay.py."""

import argparse
import csv
import gzip
import hashlib
import itertools
import json
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw
from pxr import Usd, UsdGeom, UsdPhysics
from scipy.spatial.transform import Rotation
from bench import add_official_bench

ROOT = Path(__file__).resolve().parents[3]
OFFICIAL = Path(os.environ.get("UNITREE_ASSETS_ROOT", ROOT / "artifacts/unitree-official"))
ASSETS = OFFICIAL / "unitree_sim_isaaclab/assets/objects"
DT = 0.002
TABLE = 0.794051338865205
SHIFTS = [(0, 0), (0.008, -0.006), (-0.009, 0.004), (0.005, 0.009)]
ARM = [
    "shoulder_pitch",
    "shoulder_roll",
    "shoulder_yaw",
    "elbow",
    "wrist_roll",
    "wrist_pitch",
    "wrist_yaw",
]
fmt = lambda vec: " ".join(str(n) for n in vec)


def load_surface(task):
    asset = ASSETS / (
        "table_with_yellowbox.usd" if task == "box" else "PackingTable/PackingTable.usd"
    )
    stage = Usd.Stage.Open(str(asset))
    cache = UsdGeom.BBoxCache(0, ["default", "render", "proxy"])
    bounds = {}
    for prim in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies()):
        if prim.HasAPI(UsdPhysics.CollisionAPI) or prim.GetName().endswith("_TableTop"):
            box = cache.ComputeWorldBound(prim).ComputeAlignedRange()
            bounds[str(prim.GetPath())] = [list(box.GetMin()), list(box.GetMax())]
    return dict(
        asset=str(asset.relative_to(OFFICIAL)),
        sha256=hashlib.sha256(asset.read_bytes()).hexdigest(),
        asset_frame_bounds=bounds,
    )


def model_for(task, shift, surface):
    xml = OFFICIAL / "g1d-dex1-preview.xml"
    tree = ET.parse(xml).getroot()
    tree.find("compiler").set("meshdir", str(OFFICIAL / "unitree_ros/robots/g1_d_description"))
    ET.SubElement(
        tree,
        "option",
        timestep=str(DT),
        integrator="implicitfast",
        iterations="60",
        cone="elliptic",
    )
    world = tree.find("worldbody")
    actuator = ET.SubElement(tree, "actuator")
    names = ["right_" + s + "_joint" for s in ARM]
    for body in world.iter("body"):
        joint = body.find("joint")
        if joint is None:
            continue
        name = joint.get("name")
        if name in names or name.startswith("right_dex1_finger_joint"):
            body.set("gravcomp", "1")
            is_arm = name in names
            joint.set("armature", ".08" if is_arm else ".025")
            joint.set("damping", "5" if is_arm else "1")
            ET.SubElement(
                actuator,
                "position",
                joint=name,
                name=name,
                kp="1100" if is_arm else "2800",
                kv="16" if is_arm else "12",
            )
        else:
            if name in ("LZ_mt_Joint", "LZ_it_Joint"):
                pos = np.fromstring(body.get("pos"), sep=" ")
                pos[2] += 0.12 if task == "box" else 0.075
                body.set("pos", fmt(pos))
            body.remove(joint)
    for geom in world.iter("geom"):
        geom.set("contype", "0")
        geom.set("conaffinity", "0")
        if geom.get("group") != "1":
            geom.set("group", "3")

    def box(parent, name, pos, half, color, **attrs):
        return ET.SubElement(
            parent,
            "geom",
            name=name,
            type="box",
            pos=fmt(pos),
            size=fmt(half),
            rgba=color,
            friction="1.5 .005 .0001",
            condim="4",
            **attrs,
        )

    for i, sign in [(1, -1), (2, 1)]:
        # On the distal, overlapping finger meshes q=0 is closed and positive slide opens them.
        body = world.find(f".//body[@name='right_dex1_finger_link_{i}']")
        box(
            body,
            f"finger_pad_{i}",
            [0.054, sign * 0.028, sign * 0.010658],
            [0.014, 0.003, 0.009],
            ".15 .16 .18 1",
            solref=".008 1",
            solimp=".95 .99 .001",
            mass=".001",
        )
    wrist = world.find(".//body[@name='right_wrist_yaw_link']")
    ET.SubElement(wrist, "site", name="grasp", pos=".1588 0 0", size=".001", rgba="0 0 0 0")
    ET.SubElement(world, "light", pos="1 -2 3", dir="-.3 .6 -1")
    ET.SubElement(
        world,
        "geom",
        type="plane",
        size="4 4 .1",
        pos="0 0 -.115",
        rgba=".20 .24 .29 1",
        contype="0",
        conaffinity="0",
    )
    tabletop = next(v for k, v in surface["asset_frame_bounds"].items() if k.endswith("_TableTop"))
    dims = (np.asarray(tabletop[1]) - tabletop[0]) / 2
    # Rotate the long side into world Y and position the robot along the working edge.
    box(
        world,
        "table",
        [0.24 + dims[1], 0, TABLE - dims[2]],
        [dims[1], dims[0], dims[2]],
        ".50 .45 .37 1",
    )
    if task == "box":
        target = np.array([0.35, -0.085])
        start = np.array([0.35, -0.245]) + shift
        walls = [
            v
            for k, v in surface["asset_frame_bounds"].items()
            if k.startswith("/Root/PackingTable_2/Cube")
        ]
        walls = np.array(walls)
        inner_lo = np.array([walls[1, 1, 0], walls[0, 1, 1]])
        inner_hi = np.array([walls[2, 0, 0], walls[3, 0, 1]])
        center = (inner_hi + inner_lo) / 2
        inside = (inner_hi - inner_lo) / 2
        for i, (lo, hi) in enumerate(walls):
            half = (hi - lo) / 2
            box(
                world,
                f"wall_{i}",
                [*((lo[:2] + hi[:2]) / 2 - center + target), TABLE + half[2]],
                half,
                ".94 .67 .10 1",
            )
        box(world, "bin_floor", [*target, TABLE + 0.002], [*inside, 0.002], ".85 .61 .10 1")
        half_height = 0.03
    else:
        start = np.array([0.37, -0.22]) + shift
        target = np.array([0.37, -0.09])
        inside = None
        half_height = 0.175
        ET.SubElement(
            world,
            "geom",
            name="target",
            type="cylinder",
            pos=fmt([*target, TABLE + 0.0001]),
            size=".05 .0001",
            rgba=".27 .65 .56 1",
            contype="0",
            conaffinity="0",
        )
    obj = ET.SubElement(
        world, "body", name="object", pos=fmt([*start, TABLE + half_height + 0.001])
    )
    ET.SubElement(obj, "freejoint", name="object_joint")
    if task == "box":
        box(obj, "block", [0, 0, 0], [0.03] * 3, ".83 .11 .08 1", mass="1")
    else:
        ET.SubElement(
            obj,
            "geom",
            name="cylinder",
            type="cylinder",
            size=".018 .175",
            rgba=".38 .47 .53 1",
            mass=".4",
            friction="1.5 .005 .0001",
            condim="4",
        )
    add_official_bench(tree, world, task)
    return mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode")), start, target, inside


def solve(m, d, q, v, target, orient):
    site = m.site("grasp").id
    for _ in range(160):
        mj.mj_forward(m, d)
        err = np.r_[
            target - d.site_xpos[site],
            Rotation.from_matrix(orient @ d.site_xmat[site].reshape(3, 3).T).as_rotvec(),
        ]
        if np.linalg.norm(err) < 0.0001:
            break
        jp, jr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
        mj.mj_jacSite(m, d, jp, jr, site)
        j = np.vstack([jp[:, v], jr[:, v]])
        step = j.T @ np.linalg.solve(j @ j.T + 0.0001 * np.eye(6), err)
        d.qpos[q] = np.clip(
            d.qpos[q] + np.clip(step, -0.12, 0.12),
            *m.jnt_range[[m.joint("right_" + s + "_joint").id for s in ARM]].T,
        )
    return d.qpos[q].copy(), float(np.linalg.norm(err[:3]))


def run(task, shift, number, out, surface, render):
    m, start, target, inside = model_for(task, shift, surface)
    d, ik = mj.MjData(m), mj.MjData(m)
    q = np.array([m.joint("right_" + s + "_joint").qposadr[0] for s in ARM])
    v = np.array([m.joint("right_" + s + "_joint").dofadr[0] for s in ARM])
    acts = [m.actuator("right_" + s + "_joint").id for s in ARM]
    fingers = [m.actuator("right_dex1_finger_joint_" + str(i)).id for i in (1, 2)]
    grip_z = TABLE + (0.034 if task == "box" else 0.16)
    # A forward/downward approach lets the jaws descend beside the block.
    orient = Rotation.from_euler("y", 45 if task == "box" else 0, degrees=True).as_matrix()
    home = np.array([*start, grip_z + (0.11 if task == "box" else 0.075)])
    pick = np.array([*start, grip_z])
    lift = pick + [0, 0, 0.133 if task == "box" else 0.08]
    across = np.array([*target, lift[2]])
    release = np.array([*target, grip_z + (0.013 if task == "box" else 0.005)])
    retreat = release + ([0, 0, 0.12] if task == "box" else [-0.12, 0, 0.015])
    segments = [
        ("approach", 1.2, pick, 0.041),
        ("grip", 0.55, pick, 0),
        ("lift", 1.1, lift, 0),
        ("transfer", 1.3, across, 0),
        ("lower", 1.15, release, 0),
        ("release", 0.55, release, 0.041),
        ("withdraw", 1.0, retreat, 0.041),
        ("settle", 1.25, retreat, 0.041),
    ]
    ik.qpos[q] = (
        [0.23, -0.94, -0.12, -0.51, 1.3, 0.91, -0.46]
        if task == "box"
        else [0.58, -1.38, 0.17, -0.75, 0.95, -0.41, -0.67]
    )
    init, ikerror = solve(m, ik, q, v, home, orient)
    d.qpos[q] = init
    for i in (1, 2):
        d.qpos[m.joint("right_dex1_finger_joint_" + str(i)).qposadr] = 0.041
    d.ctrl[acts] = init
    d.ctrl[fingers] = 0.041
    oid = m.body("object").id
    objgeom = m.geom("block" if task == "box" else "cylinder").id
    goal_support = "bin_floor" if task == "box" else "table"
    previous_pos, previous_grip = home, 0.041
    sample, stable, stable_max = [], 0.0, 0.0
    max_lift, peak_force, contact_lift, rim_cross = -1.0, 0.0, False, False
    pairs = set()
    renderer = None
    if render:
        renderer = mj.Renderer(m, height=400, width=600)
        cam = mj.MjvCamera()
        cam.lookat[:] = [0.27, -0.13, 0.93]
        cam.distance, cam.azimuth, cam.elevation = 1.18, 51, -16
        encoder = subprocess.Popen(
            [
                shutil.which("ffmpeg") or "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                "600x400",
                "-r",
                "20",
                "-i",
                "-",
                "-c:v",
                "libvpx-vp9",
                "-cpu-used",
                "5",
                "-pix_fmt",
                "yuv420p",
                "-crf",
                "34",
                "-b:v",
                "0",
                str(out / "replay.webm"),
            ],
            stdin=subprocess.PIPE,
        )
    tick = 0
    for phase, duration, end, grip in segments:
        # Cartesian samples avoid a curved joint-space transfer dipping into the rim.
        keys = [d.ctrl[acts].copy()]
        for k in range(1, 11):
            point = previous_pos + (end - previous_pos) * k / 10
            joints, e = solve(m, ik, q, v, point, orient)
            keys.append(joints)
            ikerror = max(ikerror, e)
        steps = round(duration / DT)
        for n in range(steps):
            f = (n + 1) / steps
            s = f * f * (3 - 2 * f)
            k = min(int(s * 10), 9)
            d.ctrl[acts] = keys[k] + (keys[k + 1] - keys[k]) * (s * 10 - k)
            d.ctrl[fingers] = previous_grip + (grip - previous_grip) * s
            mj.mj_step(m, d)
            mj.mj_forward(m, d)
            p = d.xpos[oid].copy()
            rot = d.xmat[oid].reshape(3, 3)
            if task == "box":
                corners = np.array(list(itertools.product([-0.03, 0.03], repeat=3))) @ rot.T + p
                bottom = min(corners[:, 2])
                on_target = np.all(np.abs(corners[:, :2] - target) < inside)
            else:
                axis = rot[:, 2]
                bottom = p[2] - 0.175 * abs(axis[2]) - 0.018 * np.sqrt(max(0, 1 - axis[2] ** 2))
                on_target = np.linalg.norm(p[:2] - target) <= 0.05
            contacts = set()
            fingertip_force = 0.0
            for ci, c in enumerate(d.contact):
                if objgeom in (c.geom1, c.geom2):
                    name = m.geom(c.geom2 if c.geom1 == objgeom else c.geom1).name
                    wrench = np.zeros(6)
                    mj.mj_contactForce(m, d, ci, wrench)
                    if wrench[0] > 1e-5:
                        contacts.add(name)
                        if name.startswith("finger_pad"):
                            fingertip_force += wrench[0]
            pairs.update(contacts)
            peak_force = max(peak_force, fingertip_force)
            if phase in ("lift", "transfer"):
                max_lift = max(max_lift, bottom - TABLE)
                if bottom - TABLE > 0.05 and {"finger_pad_1", "finger_pad_2"} <= contacts:
                    contact_lift = True
                if task == "box" and phase == "transfer" and bottom > TABLE + 0.1 and on_target:
                    rim_cross = True
            speed = np.linalg.norm(d.qvel[m.joint("object_joint").dofadr[0] :][:3])
            angular = np.linalg.norm(d.qvel[m.joint("object_joint").dofadr[0] :][3:])
            pad_gap = min(
                mj.mj_geomDistance(m, d, objgeom, m.geom("finger_pad_" + str(i)).id, 1.0, None)
                for i in (1, 2)
            )
            clear = pad_gap > 0.025
            stable_now = (
                phase == "settle"
                and clear
                and on_target
                and goal_support in contacts
                and not any(x.startswith("finger_pad") for x in contacts)
                and speed < 0.005
                and angular < 0.05
            )
            stable = stable + DT if stable_now else 0.0
            stable_max = max(stable, stable_max)
            if tick % 10 == 0:
                sample.append(
                    [
                        round(d.time, 4),
                        phase,
                        *p,
                        *d.xquat[oid],
                        bottom - TABLE,
                        speed,
                        angular,
                        fingertip_force,
                        "|".join(sorted(contacts)),
                        *d.site_xpos[m.site("grasp").id],
                        *Rotation.from_matrix(
                            d.site_xmat[m.site("grasp").id].reshape(3, 3) @ orient.T
                        ).as_rotvec(),
                        *d.qpos[q],
                        *d.ctrl[acts],
                        *d.ctrl[fingers],
                    ]
                )
            if renderer and tick % 25 == 0:
                renderer.update_scene(d, camera=cam)
                im = Image.fromarray(renderer.render())
                draw = ImageDraw.Draw(im)
                draw.rounded_rectangle((12, 12, 211, 56), radius=5, fill="#f2f1e8")
                draw.text((22, 18), "G1-D + DEX1   /   " + task.upper(), fill="#24364a")
                draw.text((22, 35), f"{d.time:4.1f} s   {phase.upper()}", fill="#1a635b")
                encoder.stdin.write(im.tobytes())
                if phase == "transfer" and 0.65 < f < 0.71:
                    im.save(out / "poster.jpg", quality=94)
            tick += 1
        previous_pos, previous_grip = end, grip
    if renderer:
        renderer.close()
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("ffmpeg failed")
    with gzip.open(out / f"trajectory-{number}.csv.gz", "wt") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "time_s",
                "phase",
                "x_m",
                "y_m",
                "z_m",
                "qw",
                "qx",
                "qy",
                "qz",
                "bottom_above_table_m",
                "linear_speed_m_s",
                "angular_speed_rad_s",
                "finger_normal_force_sum_N",
                "object_contact_partners",
                "grasp_x",
                "grasp_y",
                "grasp_z",
                "orientation_error_x_rad",
                "orientation_error_y_rad",
                "orientation_error_z_rad",
                *[name + "_rad" for name in ARM],
                *[name + "_target_rad" for name in ARM],
                "finger_1_target_m",
                "finger_2_target_m",
            ]
        )
        writer.writerows(sample)
    result = dict(
        shift_xy_m=shift,
        initial_xy_m=start.tolist(),
        target_xy_m=target.tolist(),
        final_center_xy_error_m=float(np.linalg.norm(p[:2] - target)),
        final_xyz_m=p.tolist(),
        max_lift_m=max_lift,
        bilateral_contact_during_lift=contact_lift,
        final_on_target=bool(on_target),
        final_support=goal_support in contacts,
        final_min_pad_object_gap_m=pad_gap,
        clear_after_withdraw=bool(clear),
        stable_window_s=round(stable, 3),
        max_stable_window_s=round(stable_max, 3),
        peak_summed_pad_normal_force_N=peak_force,
        contact_partners=sorted(pairs),
        max_ik_target_error_m=ikerror,
        trajectory=f"trajectory-{number}.csv.gz",
    )
    if task == "box":
        result.update(
            crossed_above_rim=bool(rim_cross),
            final_all_corners_inside=bool(on_target),
            inner_half_size_m=inside.tolist(),
            final_corner_clearance_m=float(np.min(inside - np.abs(corners[:, :2] - target))),
        )
    result["success"] = bool(
        stable >= 1 and contact_lift and max_lift >= 0.05 and (task != "box" or rim_cross)
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=["cylinder", "box"])
    parser.add_argument("--single", action="store_true")
    parser.add_argument("--no-video", action="store_true")
    args = parser.parse_args()
    out = ROOT / "demo/v2" / args.task
    out.mkdir(exist_ok=True)
    surface = load_surface(args.task)
    trials = []
    for i, shift in enumerate(SHIFTS[:1] if args.single else SHIFTS):
        r = run(args.task, shift, i, out, surface, i == 0 and not args.no_video)
        trials.append(r)
        print(json.dumps(r), flush=True)
    report = dict(
        task=args.task,
        engine="MuJoCo " + mj.__version__,
        physical_execution=False,
        scene="reduced",
        source_commit="bd3c1c4ec20128c6f8de85f74e8fbe05307aea12",
        asset_revision="7df6282bb9524d1bf2f846636e6e9d2f684bbbed",
        surface=surface,
        physics_dt_s=DT,
        trajectory_sample_hz=50,
        robot_model_sha256=hashlib.sha256(
            (OFFICIAL / "g1d-dex1-preview.xml").read_bytes()
        ).hexdigest(),
        setup=dict(
            prismatic_torso_elevation_m=0.24 if args.task == "box" else 0.15,
            object_mass_kg=1 if args.task == "box" else 0.4,
            object_dimensions_m={"edge": 0.06}
            if args.task == "box"
            else {"radius": 0.018, "height": 0.35},
            fingertip_proxy_half_extents_m=[0.014, 0.003, 0.009],
            arm_servo_kp=1100,
            arm_servo_kv=16,
            arm_joint_armature=0.08,
            finger_servo_kp=2800,
            finger_servo_kv=12,
            finger_joint_armature=0.025,
        ),
        acceptance=dict(
            min_settle_s=1,
            max_linear_speed_m_s=0.005,
            max_angular_speed_rad_s=0.05,
            min_pad_gap_m=0.025,
            contact_normal_force_threshold_N=1e-5,
            initial_object_xy_known_to_controller=True,
        ),
        passes=sum(t["success"] for t in trials),
        trials=trials,
        limitations=[
            "Official G1-D/Dex1 visual meshes and seven arm joints. Fixed base and torso; no arm, palm or self-collision. Two rectangular fingertip proxies on original slides contact a free rigid object.",
            "Joint-space position servos use Cartesian IK targets, original force limits and gravity compensation. Rolled-out objects receive gravity and solver contact only. One Coulomb sliding coefficient of 1.5 approximates task materials.",
            "Tabletop reduced to the official mesh bounding box, translated and rotated into a right-arm fixture. Official bench visuals include legs and tabletop. Warehouse and unrelated props omitted. This replay uses MuJoCo.",
        ],
    )
    if args.task == "box":
        report["limitations"].append(
            "Official composed yellow-box walls terminate flush with the tabletop. Reduced scene raises their collision AABBs 100 mm and adds a 4 mm floor on the tabletop. Containment evaluates a corrected local receptacle."
        )
    (out / "result.json").write_text(json.dumps(report, indent=2) + "\n")
