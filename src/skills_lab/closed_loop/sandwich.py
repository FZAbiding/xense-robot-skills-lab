"""Astra's R1-A7-D sandwich workcell. Only the evaluator reads free-object state."""

import itertools
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import manipulation as base
import numpy as np
from pxr import Usd, UsdGeom
from scipy.optimize import least_squares

mj = base.mj
scene = base.scene
from paths import ASSETS as OFFICIAL
ASSETS = OFFICIAL / "unitree_sim_isaaclab/assets"
ROBOT = ASSETS / "urdf/r1_d_description/r1_d_with_dex1_1.urdf"
PROPS = ASSETS / "scenes/make_sandwich/src/tasks/sandwich_booth/props"
TABLE = 0.7506
PLATE_Z = 0.005
NAMES = ("bottom_bread", "lettuce", "top_bread")
HALVES = [(0.026, 0.024, 0.008), (0.028, 0.023, 0.006), (0.026, 0.024, 0.008)]
COLORS = [".64 .29 .075 1", ".15 .64 .105 1", ".94 .65 .28 1"]
DT = 0.002


def fmt(values):
    return " ".join(f"{v:.8g}" for v in values)


def visual_mesh(tree, parent, name, usd_name, dims, color):
    """Bake the official visual triangles into a centered, explicitly resized mesh."""
    stage = Usd.Stage.Open(str(PROPS / (usd_name + ".usda")))
    mesh = next(
        UsdGeom.Mesh(p)
        for p in stage.Traverse()
        if p.IsA(UsdGeom.Mesh)
        and "/Visual/" in str(p.GetPath())
        and (usd_name != "table" or p.GetName() == "Top")
    )
    vertices = np.asarray(mesh.GetPointsAttr().Get(), dtype=float)
    matrix = np.asarray(UsdGeom.XformCache().GetLocalToWorldTransform(mesh.GetPrim()))
    vertices = vertices @ matrix[:3, :3] + matrix[3, :3]
    lo, hi = vertices.min(axis=0), vertices.max(axis=0)
    vertices = (vertices - (lo + hi) / 2) * np.asarray(dims) / (hi - lo)
    indices = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
    tri, offset = [], 0
    for count in mesh.GetFaceVertexCountsAttr().Get():
        face = indices[offset : offset + count]
        tri.extend([face[0], face[i], face[i + 1]] for i in range(1, len(face) - 1))
        offset += count
    ET.SubElement(
        tree.find("asset"),
        "mesh",
        name=name,
        vertex=fmt(vertices.ravel()),
        face=" ".join(map(str, np.asarray(tri).ravel())),
    )
    return ET.SubElement(
        parent, "geom", type="mesh", mesh=name, rgba=color, contype="0", conaffinity="0", mass="0"
    )


def build_model(seed):
    urdf = ET.parse(ROBOT).getroot()
    ET.SubElement(
        ET.SubElement(urdf, "mujoco"),
        "compiler",
        meshdir=str(ROBOT.parent.resolve()),
        discardvisual="false",
        fusestatic="false",
        balanceinertia="true",
    )
    for link in urdf.findall("link"):
        for collision in link.findall("collision"):
            link.remove(collision)
    for joint in urdf.findall("joint"):
        name = joint.get("name")
        if not (
            name.startswith("right_")
            and any(s in name for s in ("shoulder", "elbow", "wrist", "finger"))
        ):
            joint.set("type", "fixed")
            if name.startswith("lift_stage"):
                origin = joint.find("origin")
                pos = np.fromstring(origin.get("xyz"), sep=" ") + 0.25 * np.fromstring(
                    joint.find("axis").get("xyz"), sep=" "
                )
                origin.set("xyz", fmt(pos))
    raw = mj.MjModel.from_xml_string(ET.tostring(urdf, encoding="unicode"))
    with tempfile.TemporaryDirectory() as temp:
        xml = Path(temp) / "robot.xml"
        mj.mj_saveLastXML(str(xml), raw)
        tree = ET.parse(xml).getroot()
    world = tree.find("worldbody")
    ET.SubElement(
        tree,
        "option",
        timestep=str(DT),
        integrator="implicitfast",
        iterations="55",
        cone="elliptic",
    )
    world.find("body").set("pos", "0 0 .155")
    act = ET.SubElement(tree, "actuator")
    for body in world.iter("body"):
        j = body.find("joint")
        if j is None:
            continue
        finger = "finger" in j.get("name")
        body.set("gravcomp", "1")
        j.set("armature", ".015" if finger else ".065")
        j.set("damping", "1" if finger else "4")
        ET.SubElement(
            act,
            "position",
            name=j.get("name"),
            joint=j.get("name"),
            kp="2000" if finger else "1450",
            kv="10" if finger else "25",
        )
    for i, sign in [(1, -1), (2, 1)]:
        body = world.find(f".//body[@name='right_dex1_finger_link_{i}']")
        ET.SubElement(
            body,
            "geom",
            name=f"pad{i}",
            type="box",
            pos=fmt([0.054, sign * 0.028, sign * 0.010658]),
            size=".013 .003 .0045",
            rgba=".19 .18 .16 1",
            friction="1.8 .008 .0001",
            solref=".005 1",
            condim="4",
            mass=".001",
        )
    ET.SubElement(
        world.find(".//body[@name='right_dex1_base_link']"),
        "site",
        name="grasp",
        pos=".1173 0 0",
        size=".001",
        rgba="0 0 0 0",
    )
    ET.SubElement(world, "light", pos=".4 -.8 2", dir="0 .3 -1", castshadow="false")
    ET.SubElement(
        world,
        "geom",
        type="plane",
        size="2 2 .1",
        pos="0 0 -.16",
        rgba=".17 .22 .23 1",
        contype="0",
        conaffinity="0",
    )
    top = ET.SubElement(world, "body", name="worktop", pos=fmt([0.69, 0, TABLE - 0.016]))
    visual_mesh(tree, top, "oak_worktop", "table", [0.94, 1.40, 0.032], ".45 .34 .24 1")
    ET.SubElement(top, "geom", name="table", type="box", size=".47 .70 .016", rgba="0 0 0 0")
    rng = np.random.default_rng(seed)
    plate_xy = np.array([0.394, -0.101]) + rng.uniform(-0.004, 0.004, 2)
    plate = ET.SubElement(world, "body", name="dish", pos=fmt([*plate_xy, TABLE]))
    shape = visual_mesh(
        tree, plate, "official_plate", "plate", [0.13, 0.13, 0.010], ".55 .79 .92 1"
    )
    shape.set("pos", "0 0 .0045")
    ET.SubElement(
        plate,
        "geom",
        name="plate",
        type="cylinder",
        size=".064 .0025",
        pos="0 0 .0025",
        rgba=".55 .79 .92 1",
    )
    for n, (xy, half, color) in enumerate(
        zip([(0.285, -0.243), (0.393, -0.248), (0.279, -0.105)], HALVES, COLORS, strict=True)
    ):
        name = NAMES[n]
        pos = np.array(xy) + rng.uniform(-0.003, 0.003, 2)
        b = ET.SubElement(world, "body", name=name, pos=fmt([*pos, TABLE + half[2] + 0.0001]))
        ET.SubElement(b, "freejoint", name="free_" + name)
        ET.SubElement(
            b,
            "geom",
            name=name,
            type="box",
            size=fmt(half),
            mass=".034" if n != 1 else ".018",
            rgba="0 0 0 0",
            friction="1.25 .006 .0002",
            condim="4",
            solref=".006 1",
        )
        visual_mesh(
            tree, b, "visual_" + name, "lettuce" if n == 1 else "bread", 2 * np.array(half), color
        )
    return mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode")), plate_xy


class Servo(base.CartesianServo):
    def __init__(self, m, d):
        self.m, self.d, self.ik = m, d, mj.MjData(m)
        joints = [m.joint("right_" + n + "_joint") for n in scene.ARM]
        self.q = np.array([j.qposadr[0] for j in joints])
        self.v = np.array([j.dofadr[0] for j in joints])
        self.acts = [m.actuator(j.name).id for j in joints]
        fingers = [m.joint(f"right_dex1_finger_joint_{i}") for i in (1, 2)]
        self.fq = [j.qposadr[0] for j in fingers]
        self.fingers = [m.actuator(j.name).id for j in fingers]
        self.site = m.site("grasp").id
        self.orient = scene.Rotation.from_euler("y", 0, degrees=True).as_matrix()
        self.goal = np.array([0.30, -0.30, TABLE + 0.125])
        self.aperture = 0.041
        self.ik.qpos[self.q] = [0.56, -0.11, -0.7, -0.59, 0.45, 0.21, 0.63]
        initial, err = self.solve(self.goal)
        if err > 0.002:
            raise RuntimeError(f"R1 home IK unreachable {err}")
        d.qpos[self.q] = d.ctrl[self.acts] = initial
        d.qpos[self.fq] = d.ctrl[self.fingers] = self.aperture

    def solve(self, target):
        def residual(angles):
            self.ik.qpos[self.q] = angles
            mj.mj_forward(self.m, self.ik)
            return np.r_[
                self.ik.site_xpos[self.site] - target,
                0.14
                * scene.Rotation.from_matrix(
                    self.orient @ self.ik.site_xmat[self.site].reshape(3, 3).T
                ).as_rotvec(),
            ]

        bounds = self.m.jnt_range[:7].T
        r = least_squares(
            residual, np.clip(self.ik.qpos[self.q], *bounds), bounds=bounds, max_nfev=80
        )
        return r.x.copy(), np.linalg.norm(residual(r.x)[:3])

    def prepare(self, end, aperture):
        before = self.goal.copy()
        self.ik.qpos[self.q] = self.d.qpos[self.q]
        keys = [self.d.ctrl[self.acts].copy()]
        for i in range(1, 11):
            q, _ = self.solve(before + (end - before) * i / 10)
            keys.append(q)
        old = self.aperture
        self.goal, self.aperture = end.copy(), aperture
        return np.asarray(keys), old

    def public(self):
        state = super().public()
        state["grip_height_mm"] = round((self.ik.site_xpos[self.site, 2] - TABLE) * 1000, 1)
        return state


class Score:
    def __init__(self, m, d, plate_xy):
        self.m, self.d, self.center = m, d, plate_xy
        self.first = False
        self.stable = 0.0
        self.best = 0.0
        self.rows = []
        self.picked = set()

    def sample(self, op, open_, record):
        m, d = self.m, self.d
        positions = np.array([d.body(n).xpos.copy() for n in NAMES])
        pairs = {tuple(sorted((m.geom(c.geom1).name, m.geom(c.geom2).name))) for c in d.contact}

        def touches(a, b):
            return tuple(sorted((a, b))) in pairs

        for i, n in enumerate(NAMES):
            if (
                touches(n, "pad1")
                and touches(n, "pad2")
                and positions[i, 2] - HALVES[i][2] > TABLE + 0.025
            ):
                self.picked.add(n)
        clear = all(not touches(n, p) for n in NAMES for p in ("pad1", "pad2"))
        inside = []
        for n, h, p in zip(NAMES, HALVES, positions, strict=True):
            corners = np.array(list(itertools.product(*[(-k, k) for k in h])))
            xyz = corners @ d.body(n).xmat.reshape(3, 3).T + p
            inside.append(bool(np.max(np.linalg.norm(xyz[:, :2] - self.center, axis=1)) < 0.063))
        withdrawn = np.min(np.linalg.norm(positions - d.site("grasp").xpos, axis=1)) > 0.055
        good = clear and open_ and withdrawn
        ordered = all(touches(a, b) for a, b in itertools.pairwise(NAMES)) and np.all(
            np.diff(positions[:, 2]) > 0.005
        )
        stable = all(
            np.linalg.norm(
                d.qvel[m.joint("free_" + n).dofadr[0] : m.joint("free_" + n).dofadr[0] + 3]
            )
            < 0.014
            and np.linalg.norm(
                d.qvel[m.joint("free_" + n).dofadr[0] + 3 : m.joint("free_" + n).dofadr[0] + 6]
            )
            < 0.12
            for n in NAMES
        )
        support = touches("plate", NAMES[0])
        self.first |= bool(support and inside[0] and good and NAMES[0] in self.picked)
        ok = good and all(inside) and support and ordered and stable and len(self.picked) == 3
        self.stable = self.stable + DT if ok else 0.0
        self.best = max(self.best, self.stable)
        if record:
            self.rows.append(
                dict(
                    time_s=round(d.time, 3),
                    op=op,
                    xyz_m=positions.round(5).tolist(),
                    pairs=sorted(pairs),
                    inside=inside,
                    released=bool(good),
                    ordered=bool(ordered),
                    stable_s=round(self.stable, 3),
                )
            )

    def result(self):
        return dict(
            success=bool(self.first and self.stable >= 2),
            single_bread_on_plate=bool(self.first),
            bilateral_grasp_and_lift=sorted(self.picked),
            continuous_stable_s=round(self.stable, 3),
            best_stable_s=round(self.best, 3),
            expected_layers=list(NAMES),
            final=self.rows[-1],
            physics_truth_trace=self.rows,
        )


class Episode(base.Episode):
    fps = 10

    def __init__(self, seed):
        self.m, plate = build_model(seed)
        self.d = mj.MjData(self.m)
        self.servo = Servo(self.m, self.d)
        self.evaluator = Score(self.m, self.d, plate)
        self.renderer = mj.Renderer(self.m, width=400, height=320)
        self.side = mj.MjvCamera()
        self.side.lookat[:] = [0.30, -0.16, TABLE + 0.065]
        self.side.azimuth = 36
        self.side.elevation = -22
        self.side.distance = 0.67
        self.overhead = mj.MjvCamera()
        self.overhead.lookat[:] = [*base.CENTER_XY, TABLE]
        self.overhead.distance = 0.8
        self.overhead.elevation = -90
        self.overhead.azimuth = 90
        self.overhead.orthographic = 1
        self._action = "reset"
        self._finished = False
        self._step_count = 0
        mj.mj_forward(self.m, self.d)
        for _ in range(100):
            mj.mj_step(self.m, self.d)
        self.instructions = (
            "Build one sandwich in the blue plate: dark toasted bread first, green "
            "lettuce next, pale golden bread last. Left image is an orthographic camera "
            "(400x320 px, 1 pixel/mm), right image is a side view. Choose the center "
            "pixel from the left panel each turn. "
            '{"op":"pick","u":...,"v":...,"height_mm":...} moves the open jaws to your '
            "chosen pixel, descends to the supplied jaw-center height above the tabletop, "
            "closes, and lifts clear. After inspecting the result, "
            '{"op":"place","u":...,"v":...,"height_mm":...} carries across, lowers the '
            "jaw midpoint to the supplied height, releases and withdraws. Both bread "
            "slices are 16 mm thick and the leaf is 12 mm thick, so center heights for "
            "picks off the table are 8 mm and 6 mm respectively. The plate's flat floor "
            "is 5 mm above table; calculate release height from floor, layers below and "
            "half the held layer thickness. After placing the last layer use "
            '{"op":"wait","seconds":2.4} for stability, then {"op":"finish"}. After each '
            "action inspect images and encoder readouts, retry a missed grasp if needed. "
            "The object positions are not supplied."
        )

    def segment(self, target, aperture, seconds, frames):
        keys, old = self.servo.prepare(target, aperture)
        ticks_per_frame = round(1 / (self.fps * DT))
        ticks = max(1, int(np.ceil(seconds * self.fps))) * ticks_per_frame
        for i in range(ticks):
            self.servo.drive(keys, old, (i + 1) / ticks)
            mj.mj_step(self.m, self.d)
            take = (i + 1) % ticks_per_frame == 0
            self.evaluator.sample(self._action, aperture > 0.038, take)
            if take:
                frames.append(self._image())

    def act(self, action):
        if self._finished:
            raise ValueError("Episode finished")
        op = action.get("op")
        self._action = op
        frames = []
        if op == "finish":
            self._finished = True
            return [self._image()]
        if op == "wait":
            seconds = float(action.get("seconds", 2.4))
            if not 0.1 <= seconds <= 5:
                raise ValueError("Wait 0.1 to 5 seconds")
            self.segment(self.servo.goal.copy(), self.servo.aperture, seconds, frames)
        elif op in ("pick", "place"):
            u, v = float(action["u"]), float(action["v"])
            h = float(action["height_mm"]) / 1000
            xy = base.unproject(u, v)
            if not (0.23 <= xy[0] <= 0.47 and -0.30 <= xy[1] <= -0.045 and 0.004 <= h <= 0.072):
                raise ValueError("Outside calibrated work area")
            raised = np.r_[xy, TABLE + 0.12]
            low = np.r_[xy, TABLE + h]
            before, after = (0.041, 0.0) if op == "pick" else (0.0, 0.041)
            for target, ap, sec in [
                (raised, before, 1.0),
                (low, before, 1.2),
                (low, after, 0.55),
                (raised, after, 1.2),
            ]:
                self.segment(target, ap, sec, frames)
            if op == "place":
                self.segment(np.array([0.30, -0.30, TABLE + 0.125]), 0.041, 0.9, frames)
        else:
            raise ValueError("Use pick, place, wait or finish")
        self._step_count += 1
        return frames

    def score(self):
        return dict(
            version="v2.6",
            issued_actions=self._step_count,
            policy_finished=self._finished,
            model=(
                "Official R1-A7-D Dex1 URDF and original visual STL geometry; lift "
                "fixed at 0.25 m per stage; mobile base and left arm fixed. The table, "
                "bread, leaf and plate visuals are triangulated from pinned Unitree "
                "sandwich_booth USDs. Reachable scaled worktop and props, flat colors, "
                "rigid cuboid food, disc plate and two fingertip collision pads. Food "
                "is moved only by solver contact. Full kitchen surroundings, food "
                "deformation and compliance are omitted."
            ),
            **self.evaluator.result(),
        )


def begin(version, seed):
    if version != "v2.6":
        raise ValueError(version)
    return Episode(seed)
