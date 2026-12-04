"""Camera- and touch-guided MuJoCo pen workcell. Private reference scoring is deferred until finish."""

import json
import math
import os
from pathlib import Path
import xml.etree.ElementTree as ET

os.environ.setdefault("MUJOCO_GL", "egl")
import mujoco as mj
import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "artifacts/unitree-official"
DT = 0.002
W, H = 480, 360
FOV = 0.056
PAPER = np.array([0.060, 0.040])
CAM_XY = np.array([0.320, -0.185])
NOMINAL_Z = 0.65
NIB = 0.0005
INSET = 0.0015
ARM = [
    "right_" + s + "_joint"
    for s in "shoulder_pitch shoulder_roll shoulder_yaw elbow wrist_roll wrist_pitch wrist_yaw".split()
]
VERSIONS = ("v1.0", "v1.1", "v1.2", "v2.2")


def make_model(rng):
    tree = ET.parse(ASSETS / "g1d-dex1-preview.xml").getroot()
    tree.find("compiler").set("meshdir", str(ASSETS / "unitree_ros/robots/g1_d_description"))
    ET.SubElement(tree, "option", timestep=str(DT), integrator="implicitfast")
    world = tree.find("worldbody")
    for g in world.iter("geom"):
        g.attrib.update(contype="0", conaffinity="0")
    acts = ET.SubElement(tree, "actuator")
    for body in world.iter("body"):
        body.set("gravcomp", "1")
        for j in list(body.findall("joint")):
            if j.get("name") not in ARM:
                body.remove(j)
            else:
                j.set("armature", ".06")
                ET.SubElement(acts, "position", joint=j.get("name"), kp="1800", kv="26")
    wrist = world.find(".//body[@name='right_wrist_yaw_link']")
    ET.SubElement(
        wrist,
        "geom",
        type="capsule",
        fromto=".115 0 .025 .115 0 -.079",
        size=".0018",
        rgba=".1 .5 .75 1",
        contype="0",
        conaffinity="0",
    )
    ET.SubElement(
        wrist,
        "geom",
        name="nib",
        type="sphere",
        pos=".115 0 -.08",
        size=str(NIB),
        rgba=".03 .12 .3 1",
        condim="1",
        solref=".006 1",
        solimp=".9 .99 .0002",
    )
    # This robot-mounted site is invisible and has no collision, mass or inertia.
    ET.SubElement(
        wrist,
        "site",
        name="tool_touch_site",
        type="sphere",
        pos=".115 0 -.08",
        size=str(NIB),
        rgba="0 0 0 0",
    )
    ET.SubElement(
        ET.SubElement(tree, "sensor"), "touch", name="pen_normal_force", site="tool_touch_site"
    )
    xyz = np.r_[CAM_XY + rng.uniform(-0.002, 0.002, 2), NOMINAL_Z + rng.uniform(-0.00045, 0.00045)]
    paper = ET.SubElement(world, "body", name="sheet", pos=" ".join(map(str, xyz)))
    ET.SubElement(
        paper,
        "geom",
        name="paper",
        type="box",
        size=".030 .020 .0005",
        pos="0 0 -.0005",
        rgba=".70 .68 .64 1",
        condim="1",
        solref=".006 1",
        solimp=".9 .99 .0002",
    )
    for x in (-0.03 + INSET, 0.03 - INSET):
        for y in (-0.02 + INSET, 0.02 - INSET):
            ET.SubElement(
                paper,
                "geom",
                type="cylinder",
                size=".00065 .000015",
                pos=f"{x} {y} .000012",
                rgba=".65 .005 .20 1",
                contype="0",
                conaffinity="0",
            )
    ET.SubElement(
        world,
        "geom",
        type="box",
        size=".24 .24 .017",
        pos=".51 -.18 .631",
        rgba=".23 .26 .27 1",
        contype="0",
        conaffinity="0",
    )
    ET.SubElement(
        world,
        "camera",
        name="overhead",
        pos=f"{CAM_XY[0]} {CAM_XY[1]} .76",
        xyaxes="1 0 0 0 1 0",
        projection="orthographic",
        fovy=str(FOV),
    )
    ET.SubElement(
        world, "light", pos=".4 -.4 1.2", dir="-.18 .4 -1", diffuse=".4 .4 .4", castshadow="false"
    )
    return mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode"))


class WritingEpisode:
    fps = 15
    instructions = (
        "The camera looks down on a 60 × 40 mm sheet. Four small magenta dots mark its corners. "
        "Coordinates u and v span 0 to 1000 from the paper’s left to right and top to bottom. "
        'Return {"type":"stroke","points":[[u,v],[u,v],...]} for ONE continuous pen stroke. '
        "Supply every corner or curve point in order. The pen lowers to touch, follows your points, "
        "lifts and parks after each stroke. Inspect the next camera image to continue. "
        'Return {"type":"finish"} when done.'
    )

    def __init__(self, version, seed):
        if version not in VERSIONS:
            raise ValueError(f"unknown writing version {version}")
        self.version = version
        self.model = make_model(np.random.default_rng(seed))
        self.data = mj.MjData(self.model)
        self.ref = mj.MjData(self.model)
        self.touch_adr = self.model.sensor("pen_normal_force").adr[0]
        self.tool_site = self.model.site("tool_touch_site").id
        self._ink_contact = False
        self.nib = self.model.geom("nib").id
        self.sheet = self.model.geom("paper").id
        self.renderer = mj.Renderer(self.model, height=H, width=W, max_geom=6000)
        self.park = np.r_[CAM_XY + [-0.064, -0.050], NOMINAL_Z + 0.014]
        self.target = self.park.copy()
        self.end = False
        self.traces = []
        self.render_traces = []
        self.on = False
        self.force = 0.0
        self.ticks = 0
        self.next_frame = 0
        self.history = []
        self.series = []
        self.phase = "reset"
        self.stroke_count = 0
        self.data.qpos[:] = self._ik(self.park)
        self.data.ctrl[:] = self.data.qpos
        mj.mj_forward(self.model, self.data)
        self._frames = []

    def _ik(self, target):
        for _ in range(90):
            mj.mj_fwdPosition(self.model, self.ref)
            delta = target - self.ref.site_xpos[self.tool_site]
            if np.linalg.norm(delta) < 1e-6:
                return self.ref.qpos.copy()
            J = np.zeros((3, self.model.nv))
            mj.mj_jacSite(self.model, self.ref, J, None, self.tool_site)
            dq = J.T @ np.linalg.solve(J @ J.T + 1e-6 * np.eye(3), delta)
            self.ref.qpos[:] = np.clip(
                self.ref.qpos + np.clip(dq, -0.1, 0.1), *self.model.jnt_range.T
            )
        raise RuntimeError("command beyond arm workspace")

    def _read_touch(self):
        self.force = float(self.data.sensordata[self.touch_adr])
        self.on = self.force > 0

    def _deposit_ink(self):
        touching_paper = False
        for i, c in enumerate(self.data.contact):
            if {c.geom1, c.geom2} != {self.nib, self.sheet} or c.efc_address < 0:
                continue
            w = np.zeros(6)
            mj.mj_contactForce(self.model, self.data, i, w)
            if w[0] > 0:
                touching_paper = True
                if not self._ink_contact:
                    self.traces.append([])
                    self.render_traces.append([])
                self.traces[-1].append(c.pos.copy())
                ink = self.render_traces[-1]
                if not ink or np.linalg.norm(ink[-1] - c.pos) > 0.00015:
                    ink.append(c.pos.copy())
        self._ink_contact = touching_paper

    def _image(self, overview=False):
        camera = "overhead"
        if overview:
            camera = mj.MjvCamera()
            camera.lookat[:] = [0.17, -0.08, 0.83]
            camera.distance, camera.azimuth, camera.elevation = 1.00, 42, -22
        self.renderer.update_scene(self.data, camera=camera)
        scene = self.renderer.scene
        for tr in self.render_traces:
            for a, b in zip(tr, tr[1:]):
                if scene.ngeom >= len(scene.geoms):
                    raise RuntimeError("ink render capacity exceeded")
                geom = scene.geoms[scene.ngeom]
                mj.mjv_initGeom(
                    geom,
                    mj.mjtGeom.mjGEOM_CAPSULE,
                    np.zeros(3),
                    np.zeros(3),
                    np.eye(3).ravel(),
                    np.array([0.025, 0.12, 0.56, 1]),
                )
                mj.mjv_connector(geom, mj.mjtGeom.mjGEOM_CAPSULE, NIB, a, b)
                scene.ngeom += 1
        return Image.fromarray(self.renderer.render())

    def _frame(self):
        im = Image.new("RGB", (2 * W, H))
        im.paste(self._image(True), (0, 0))
        im.paste(self._image(), (W, 0))
        return im

    def observe(self):
        return self._image(), {
            "joint_position_rad": self.data.qpos.tolist(),
            "pen_contact": self.on,
            "normal_force_N": round(self.force, 5),
            "simulation_time_s": round(self.ticks * DT, 4),
        }

    def _calibrated_xy(self, uv):
        # Detect printed fiducials from RGB. These are the only sheet localization inputs to control.
        rgb = np.asarray(self._image()).astype(float)
        r, g, b = rgb.transpose(2, 0, 1)
        labels, n = ndimage.label((r > 100) & (r > 1.25 * b) & (b > 1.55 * g) & (r > 2 * g))
        centers = []
        for i in range(1, n + 1):
            y, x = np.nonzero(labels == i)
            if 12 <= len(x) <= 150:
                centers.append([x.mean() + 0.5, y.mean() + 0.5])
        if len(centers) != 4:
            raise RuntimeError(
                f"camera registration found {len(centers)} visible markers, expected four"
            )
        px = np.array(centers)
        ordered = px[np.argsort(px[:, 1])].reshape(2, 2, 2)
        for row in ordered:
            row[:] = row[np.argsort(row[:, 0])]
        f = (uv / 1000 * PAPER - INSET) / (PAPER - 2 * INSET)
        pixels = []
        for u, v in f:
            top = (1 - u) * ordered[0, 0] + u * ordered[0, 1]
            bottom = (1 - u) * ordered[1, 0] + u * ordered[1, 1]
            pixels.append((1 - v) * top + v * bottom)
        # Calibrated orthographic pixels to robot plane, independent of the randomized paper position.
        return CAM_XY + (np.array(pixels) - [W / 2, H / 2]) * np.array([1, -1]) * FOV / H

    def _move(self, target, duration, smooth=True):
        target = np.asarray(target)
        begin = self.data.ctrl.copy()
        end = self._ik(target)
        ticks = max(1, math.ceil(duration / DT))
        for i in range(1, ticks + 1):
            a = i / ticks
            if smooth:
                a = a * a * (3 - 2 * a)
            self.data.ctrl[:] = begin + (end - begin) * a
            mj.mj_step(self.model, self.data)
            self._read_touch()
            self._deposit_ink()
            clearance = (
                self.data.geom_xpos[self.nib, 2] - NIB - self.data.geom_xpos[self.sheet, 2] - 0.0005
            )
            self.series.append(
                (self.ticks * DT, self.stroke_count, self.phase, clearance, self.force, self.on)
            )
            self.ticks += 1
            if self.ticks * DT >= self.next_frame:
                self._frames.append(self._frame())
                self.next_frame += 1 / self.fps
        self.target = target.copy()

    def act(self, action):
        if self.end:
            raise ValueError("episode already finished")
        if not isinstance(action, dict):
            raise ValueError("expected an action object")
        if action.get("type") == "finish":
            self.end = True
            return [self._frame()]
        if action.get("type") != "stroke":
            raise ValueError("action type must be stroke or finish")
        uv = np.asarray(action.get("points"), dtype=float)
        if (
            uv.ndim != 2
            or uv.shape[1] != 2
            or not 2 <= len(uv) <= 200
            or not np.isfinite(uv).all()
            or np.any((uv < 0) | (uv > 1000))
        ):
            raise ValueError("expected 2–200 finite [u,v] paper points from 0 to 1000")
        path = self._calibrated_xy(uv)
        self.stroke_count += 1
        high = NOMINAL_Z + 0.012
        self._frames = []
        self.phase = "transfer"
        self._move(np.r_[path[0], high], 0.35)
        self.phase = "lower"
        self._move(np.r_[path[0], NOMINAL_Z + 0.0015], 0.25)
        while not self.on and self.target[2] > NOMINAL_Z - 0.0012:
            self._move(self.target - [0, 0, 0.00010], 0.028)
        if not self.on:
            self._move(self.park, 0.35)
            raise RuntimeError("bounded tactile descent found no paper")
        self.phase = "write"
        write_z = self.target[2] - 0.00032
        self._move(np.r_[path[0], write_z], 0.06)
        for x0, x1 in zip(path, path[1:]):
            length = np.linalg.norm(x1 - x0)
            if length < 1e-7:
                continue
            n = math.ceil(length / 0.001)
            for goal in np.linspace(x0, x1, n + 1)[1:]:
                self._move(np.r_[goal, write_z], length / n / 0.012, False)
        self._move(self.target, 0.08)
        self.phase = "lift"
        self._move(np.r_[path[-1], high], 0.28)
        self.phase = "transfer"
        self._move(self.park, 0.35)
        self._move(self.park, 0.05)
        self.history.append({"issued_stroke": self.stroke_count, "contact_at_park": self.on})
        frames, self._frames = self._frames, []
        return frames

    def score(self):
        if not self.end:
            raise RuntimeError("private scoring requires finish")
        # No private centerline reference participates in observations, robot motion, or contact.
        paths = {
            "v1.0": ROOT / "artifacts/isaac-preflight/skill-smoke-XSi67z/ready/strokes.json",
            "v1.1": ROOT / "demo/g1d-x/strokes.json",
            "v1.2": ROOT / "demo/g1d-xense/strokes.json",
            "v2.2": ROOT / "demo/g1d-xense/strokes.json",
        }
        truth = [
            np.array(s["points_uv_m"])
            for s in json.loads(paths[self.version].read_text())["strokes"]
        ]
        center = self.data.geom_xpos[self.sheet, :2]
        measured = [
            (np.array(trace)[:, :2] - center) * [1, -1] + PAPER / 2 for trace in self.traces
        ]

        def dense(p):
            if len(p) == 1:
                return p
            return np.vstack(
                [
                    np.linspace(a, b, max(2, math.ceil(np.linalg.norm(a - b) / 0.00004) + 1))
                    for a, b in zip(p, p[1:])
                ]
            )

        def metric(p, q):
            p, q = dense(p), dense(q)
            return float(max(cKDTree(q).query(p)[0].max(), cKDTree(p).query(q)[0].max()) + 0.00002)

        bounds = [metric(p, q) for p, q in zip(measured, truth)]
        transfer_ink = sum(on for _, _, phase, _, _, on in self.series if phase == "transfer")
        forces = [f for _, _, _, _, f, on in self.series if on]
        ok = (
            transfer_ink == 0
            and len(measured) == len(truth) == self.stroke_count
            and all(x <= 0.001 for x in bounds)
        )
        return {
            "passed": ok,
            "lateral_transfer_ink_samples": transfer_ink,
            "max_measured_normal_force_N": max(forces, default=0.0),
            "physics_samples": len(self.series),
            "expected_strokes": len(truth),
            "issued_strokes": self.stroke_count,
            "measured_contact_segments": len(measured),
            "per_stroke_symmetric_hausdorff_upper_m": bounds,
            "tolerance_m": 0.001,
            "total_simulated_time_s": self.ticks * DT,
            "reference_file": str(paths[self.version].relative_to(ROOT)),
            "all_parked_without_contact": all(not s["contact_at_park"] for s in self.history),
        }

    def save_evidence(self, path):
        if not self.end:
            raise RuntimeError("private telemetry export requires finish")
        import gzip, csv

        with gzip.open(path, "wt", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "sim_time_s",
                    "action_1based",
                    "phase",
                    "tip_bottom_above_paper_m",
                    "normal_force_N",
                    "pen_contact",
                ]
            )
            writer.writerows(self.series)

    def close(self):
        self.renderer.close()


def begin(version, seed):
    return WritingEpisode(version, seed)


def serve():
    """One JSON command per stdin line. Observations and optional frame captures are written under the session dir."""
    import argparse
    import sys

    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    episode = None
    index = 0
    try:
        for line in sys.stdin:
            try:
                req = json.loads(line)
                op = req["op"]
                if op == "begin":
                    if episode is not None:
                        raise ValueError("episode already open")
                    episode = begin(req["version"], req["seed"])
                    value = {"instructions": episode.instructions, "fps": episode.fps}
                elif episode is None:
                    raise ValueError("begin an episode first")
                elif op == "observe":
                    im, public = episode.observe()
                    path = args.output / f"observation-{index:05d}.png"
                    im.save(path)
                    value = {"image": str(path.resolve()), "proprio": public}
                elif op == "act":
                    frames = episode.act(req["action"])
                    value = {"captured_frames": len(frames)}
                    if req.get("save_frames"):
                        folder = args.output / f"action-{index:05d}"
                        folder.mkdir()
                        for i, im in enumerate(frames):
                            im.save(folder / f"{i:05d}.png")
                        value["frames_directory"] = str(folder.resolve())
                elif op == "score":
                    value = episode.score()
                    episode.save_evidence(args.output / "physics.csv.gz")
                elif op == "close":
                    print(json.dumps({"ok": True}), flush=True)
                    break
                else:
                    raise ValueError(f"unknown command {op}")
                print(json.dumps({"ok": True, "result": value}), flush=True)
            except (ValueError, KeyError, RuntimeError) as exc:
                print(json.dumps({"ok": False, "error": str(exc)}), flush=True)
            index += 1
    finally:
        if episode is not None:
            episode.close()


if __name__ == "__main__":
    serve()
