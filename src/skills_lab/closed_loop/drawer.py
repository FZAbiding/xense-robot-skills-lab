"""v2.5 passive prismatic drawer; policy interface uses calibrated RGB and joint encoders."""

import hashlib
import itertools
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np
from pxr import Usd, UsdGeom, UsdPhysics

import manipulation as shared
from manipulation import mj, scene, TABLE

ASSET = scene.ASSETS / "drawers/cabinet_collider.usd"
SCALE = np.array([-0.34, -0.22, 0.68])  # Rotate 180 degrees about Z, then fit the bench.
FRONT_X = 0.413
TOP_FLOOR_Z = 0.048
ORIGIN = np.array([FRONT_X + 0.325 * 0.34, -0.116, TABLE + TOP_FLOOR_Z - 0.277 * 0.68])
HALF = 0.025
CORNERS = np.array(list(itertools.product([-HALF, HALF], repeat=3)))


def vec(x):
    return " ".join(f"{v:.9g}" for v in x)


def fixture(seed, extended_handle):
    rng = np.random.default_rng(seed)
    m, *_ = scene.model_for("box", rng.uniform(-0.012, 0.012, 2), scene.load_surface("box"))
    with tempfile.TemporaryDirectory() as tmp:
        fn = Path(tmp) / "robot.xml"
        mj.mj_saveLastXML(str(fn), m)
        tree = ET.parse(fn).getroot()
    world = tree.find("worldbody")
    for g in list(world.findall("geom")):
        if g.get("name", "").startswith(("wall_", "bin_floor")):
            world.remove(g)
    obj = world.find("body[@name='object']")
    x = 0.333 + rng.uniform(-0.012, 0.012)
    y = -0.26 + rng.uniform(-0.01, 0.01)
    obj.set("pos", vec([x, y, TABLE + HALF + 0.001]))
    obj.find("geom").attrib.update(size=vec([HALF] * 3), mass=".55")
    origin = ORIGIN + np.r_[rng.uniform(-0.005, 0.005, 2), 0]
    cabinet = ET.SubElement(world, "body", name="cabinet", pos=vec(origin))
    drawer = ET.SubElement(cabinet, "body", name="drawer_top")
    stage = Usd.Stage.Open(str(ASSET))
    cache = UsdGeom.XformCache()
    joint = UsdPhysics.PrismaticJoint.Get(stage, "/Root/cabinet/sektion/drawer_top_joint")
    assert joint.GetAxisAttr().Get() == "X" and joint.GetLowerLimitAttr().Get() == 0
    travel = joint.GetUpperLimitAttr().Get() * abs(SCALE[0])
    ET.SubElement(
        drawer,
        "joint",
        type="slide",
        axis="-1 0 0",
        name="drawer_joint",
        range=vec([0, travel]),
        damping="4",
        frictionloss=".7",
        armature=".12",
    )
    ET.SubElement(drawer, "inertial", pos="0 0 .2", mass=".65", diaginertia=".003 .003 .004")
    bounds = {}
    asset = tree.find("asset")
    for p in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies()):
        if not p.IsA(UsdGeom.Mesh):
            continue
        path = str(p.GetPath())
        part = path.split("/")[3]
        dynamic = part in ("drawer_top", "drawer_handle_top")
        parent = drawer if dynamic else cabinet
        mesh = UsdGeom.Mesh(p)
        xyz = (
            np.array(
                [cache.GetLocalToWorldTransform(p).Transform(v) for v in mesh.GetPointsAttr().Get()]
            )
            * SCALE
        )
        lo, hi = xyz.min(0), xyz.max(0)
        if "/visuals/" in path:
            idx = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
            triangles = []
            ofs = 0
            for count in mesh.GetFaceVertexCountsAttr().Get():
                face = idx[ofs : ofs + count]
                triangles.extend((face[0], face[i], face[i + 1]) for i in range(1, count - 1))
                ofs += count
            ET.SubElement(
                asset,
                "mesh",
                name=part,
                vertex=vec(xyz.ravel()),
                face=" ".join(map(str, np.ravel(triangles))),
            )
            col = ".79 .71 .58 1" if "drawer" in part else ".32 .39 .42 1"
            if "handle" in part or "nob" in part:
                col = ".20 .32 .36 1"
            ET.SubElement(
                parent,
                "geom",
                name=part + "_visual",
                type="mesh",
                mesh=part,
                contype="0",
                conaffinity="0",
                mass="0",
                rgba=col,
            )
            if part == "drawer_handle_top":
                grip = (lo + hi) / 2
        elif "/collisions/" in path and part in ("sektion", "drawer_top"):
            name = p.GetName()
            bounds[name] = [lo, hi]
            ET.SubElement(
                parent,
                "geom",
                name=name,
                type="box",
                size=vec((hi - lo) / 2),
                pos=vec((lo + hi) / 2),
                rgba="0 0 0 0",
                mass="0",
                contype="2",
                conaffinity="1",
                friction=".9 .006 .0001",
            )
    # Wear sleeve rigidly fixed to the USD handle supplies visible colour and broad jaw surfaces.
    extension = 0.026 if extended_handle else 0.0
    if extended_handle:
        ET.SubElement(
            drawer,
            "geom",
            name="handle_extension",
            type="box",
            pos=vec(grip + [-0.019, 0, 0]),
            size=".020 .005 .006",
            contype="2",
            conaffinity="1",
            mass="0",
            rgba=".25 .38 .42 1",
        )
    ET.SubElement(
        drawer,
        "geom",
        name="handle_sleeve",
        type="box",
        pos=vec(grip + [-0.008 - extension, 0, 0]),
        size=".012 .011 .022",
        mass="0",
        contype="2",
        conaffinity="1",
        friction="2 .008 .0001",
        rgba=".04 .65 .77 1",
        condim="4",
    )
    floors = np.asarray([bounds[f"drawer_top_collision{n}"] for n in (4, 5)])
    lo = floors[:, 0, :].min(0)
    hi = floors[:, 1, :].max(0)
    # Conservative wall-to-wall limits using inner faces from the source collider pieces.
    lo[0] = bounds["drawer_top_collision0"][1][0]
    hi[0] = min(bounds[f"drawer_top_collision{i}"][0][0] for i in (1, 2))
    lo[1] = bounds["drawer_top_collision6"][1][1]
    hi[1] = bounds["drawer_top_collision3"][0][1]
    return mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode")), lo, hi


class Evaluator:
    def __init__(self, m, d, lo, hi):
        self.m, self.d = m, d
        self.lo, self.hi = lo, hi
        self.body = m.body("drawer_top").id
        self.block = m.geom("block").id
        self.pads = [m.geom(f"finger_pad_{i}").id for i in (1, 2)]
        self.sleeve = m.geom("handle_sleeve").id
        self.joint = m.joint("drawer_joint").qposadr[0]
        self.obj = m.body("object").id
        self.initial = float(d.qpos[self.joint])
        self.max_open = self.peak = 0.0
        self.handle_open = self.handle_close = self.lifted = self.deposited = False
        self.stable = 0.0
        self.rows = []

    def sample(self, action, jaw_open, capture):
        m, d = self.m, self.d
        q = float(d.qpos[self.joint])
        self.max_open = max(q, self.max_open)
        partners = set()
        handle = set()
        for i, c in enumerate(d.contact):
            force = np.zeros(6)
            mj.mj_contactForce(m, d, i, force)
            if force[0] <= 1e-5:
                continue
            n = {m.geom(c.geom1).name, m.geom(c.geom2).name}
            if "block" in n:
                partners.update(n - {"block"})
            if "handle_sleeve" in n:
                handle.update(n - {"handle_sleeve"})
        bilateral = {"finger_pad_1", "finger_pad_2"}
        if q > self.initial + 0.045 and bilateral <= handle:
            self.handle_open = True
        if self.handle_open and self.max_open > 2 * HALF and q < 0.012 and handle & bilateral:
            self.handle_close = True
        points = CORNERS @ d.xmat[self.obj].reshape(3, 3).T + d.xpos[self.obj]
        self.peak = max(self.peak, float(points[:, 2].min() - TABLE))
        if (points[:, 2].min() - TABLE) > 0.035 and bilateral <= partners:
            self.lifted = True
        loc = points - d.xpos[self.body]
        margin = min((loc[:, :2] - self.lo[:2]).min(), (self.hi[:2] - loc[:, :2]).min())
        supported = bool(partners & {"drawer_top_collision4", "drawer_top_collision5"})
        released = not bool(partners & bilateral)
        inside = (
            margin >= 0
            and loc[:, 2].min() >= self.hi[2] - 0.002
            and loc[:, 2].max() < 0.405 * SCALE[2]
        )
        if self.lifted and q > 2 * HALF and inside and supported and released:
            self.deposited = True
        vel = d.qvel[m.joint("object_joint").dofadr[0] :][:6]
        gap = min(
            mj.mj_geomDistance(m, d, obj, pad, 1.0, None)
            for obj in (self.block, self.sleeve)
            for pad in self.pads
        )
        stable = (
            inside
            and supported
            and released
            and gap >= 0.025
            and q <= 0.01
            and np.linalg.norm(vel[:3]) < 0.006
            and np.linalg.norm(vel[3:]) < 0.06
        )
        self.stable = self.stable + scene.DT if stable else 0.0
        self.final = dict(
            final_drawer_displacement_m=q,
            end_effector_clearance_m=float(gap),
            final_object_corner_margin_m=float(margin),
            final_object_inside=bool(inside),
            final_floor_support=supported,
            final_gripper_released=released,
            final_jaw_open=bool(jaw_open),
            object_world_xyz_m=d.xpos[self.obj].tolist(),
        )
        if capture:
            self.rows.append(
                dict(
                    time_s=round(float(d.time), 3),
                    action=action,
                    slide_m=q,
                    jaw_clearance_m=float(gap),
                    corner_margin_m=float(margin),
                    block_xyz_m=d.xpos[self.obj].tolist(),
                    block_contacts=sorted(partners),
                    handle_contacts=sorted(handle),
                )
            )

    def result(self):
        opened = self.max_open - self.initial >= 0.09 and self.handle_open
        closed = self.final["final_drawer_displacement_m"] <= 0.01 and self.handle_close
        return dict(
            success=bool(
                opened
                and self.deposited
                and closed
                and self.stable >= 1
                and self.final["final_jaw_open"]
            ),
            opening_success=bool(opened),
            deposit_success=self.deposited,
            closing_success=bool(closed),
            initial_drawer_displacement_m=self.initial,
            maximum_drawer_displacement_m=self.max_open,
            maximum_cube_bottom_lift_m=self.peak,
            bilateral_block_lift=self.lifted,
            continuous_stable_s=round(self.stable, 3),
            **self.final,
            physics_truth_trace=self.rows,
            source_asset=str(ASSET.relative_to(scene.OFFICIAL)),
            source_sha256=hashlib.sha256(ASSET.read_bytes()).hexdigest(),
            adaptations="Official cabinet visual mesh, USD convex part AABBs, top slide travel scaled to 136 mm. Upper drawer scale X .34, Y .22, Z .68; full cabinet rotated 180 degrees about Z and inset into bench. Lower joints fixed. Passive rail .65 kg, damping 4, friction .7 N; fitted cyan grip sleeve. 50 mm free cube reduced from stock 3 kg to .55 kg. No warehouse; official G1-D right-arm fixed bench rig and encoder-driven jaws.",
        )


class Episode(shared.Episode):
    def __init__(self, seed, extended_handle=True):
        self.task = "drawer"
        self.m, lo, hi = fixture(seed, extended_handle)
        self.extended_handle = extended_handle
        self.d = mj.MjData(self.m)
        self.servo = shared.CartesianServo(self.m, self.d, "box")
        self._action = "reset"
        self._finished = False
        self._step_count = 0
        self.renderer = mj.Renderer(self.m, width=shared.WIDTH, height=shared.HEIGHT)
        self.side = mj.MjvCamera()
        self.side.lookat[:] = [0.34, -0.13, TABLE + 0.075]
        self.side.azimuth, self.side.elevation, self.side.distance = 148, -21, 0.59
        self.overhead = mj.MjvCamera()
        self.overhead.lookat[:] = [*shared.CENTER_XY, TABLE]
        self.overhead.distance, self.overhead.elevation, self.overhead.azimuth = 0.8, -90, 90
        self.overhead.orthographic = 1
        mj.mj_forward(self.m, self.d)
        for _ in range(100):
            mj.mj_step(self.m, self.d)
        mj.mj_forward(self.m, self.d)
        self._evaluator = Evaluator(self.m, self.d, lo, hi)
        self._evaluator.sample("reset", True, True)
        self.instructions = (
            "The upper drawer starts closed. Its cyan grip sleeve is a vertical handle, jaw center height 77 mm above the table. "
            "Its horizontal passive rail opens to the LEFT in the overhead camera; 1 px equals 1 mm, travel 136 mm. "
            "Pinch the visible cyan grip, pull left about 130 mm without changing height. Check that the visible handle has moved at least 90 pixels before letting go. Release and withdraw above the rim. "
            "Pick the free red 50 mm cube at center height 27 mm, and carry it above the open drawer, clearing 125 mm rim. "
            "The bottom of the drawer is 48 mm above the tabletop. Place it inside, release and withdraw. "
            "Close the drawer by gripping its current visible cyan handle and moving right to the original closed location. "
            "Release the handle, move away and let the cube settle for 1 s. Observe before choosing each new subgoal. "
            "The LEFT image is calibrated 400x320 overhead RGB. u increases right, v down. Jaw center is the cyan cross and in encoders. "
            'Use {"op":"path","steps":[{"op":"goto","u":200,"v":100,"height_mm":160},{"op":"goto","height_mm":77},{"op":"close"}]} '
            "to send a short generic move sequence; open, close, goto, wait (seconds), and finish are also accepted individually. "
            "Choose ALL target coordinates from the camera. Heights are mm above table. Omit u and v together to retain commanded XY; omit height_mm to retain height. "
            "Plan short sequences per subgoal, then check the resulting image. No automatic grasp, object, or handle tracking."
        )

    def act(self, action):
        if action.get("op") != "path":
            return super().act(action)
        steps = action.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
            raise ValueError("path requires 1 to 8 steps")
        if not all(
            isinstance(s, dict) and s.get("op") in ("goto", "open", "close", "wait") for s in steps
        ):
            raise ValueError("path steps must be goto/open/close/wait")
        frames = []
        for step in steps:
            frames.extend(super().act(step))
        return frames

    def score(self):
        return dict(
            version="v2.5",
            handle_extension_m=0.026 if self.extended_handle else 0.0,
            issued_actions=self._step_count,
            policy_finished=self._finished,
            **self._evaluator.result(),
        )


def begin(version, seed):
    if version != "v2.5":
        raise ValueError("expected v2.5")
    return Episode(seed)
