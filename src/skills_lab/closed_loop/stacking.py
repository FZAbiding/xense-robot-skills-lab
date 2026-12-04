"""Online RGB/proprioceptive G1-D stacking on the stock-workbench MuJoCo fixture."""

import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from PIL import ImageDraw

from manipulation import CartesianServo, Episode, TABLE, WIDTH, HEIGHT, CENTER_XY, mj, scene

COLORS = {"red": ".85 .07 .045 1", "green": ".03 .65 .17 1", "yellow": "1 .76 .035 1"}
EDGE = 0.05


def create_model(seed):
    # Reuse the identical robot, actuator, pad and bench configuration of v2.3.
    original, _, _, _ = scene.model_for("box", (0.0, 0.0), scene.load_surface("box"))
    with tempfile.TemporaryDirectory() as folder:
        filename = Path(folder) / "fixture.xml"
        mj.mj_saveLastXML(str(filename), original)
        tree = ET.parse(filename).getroot()
    world = tree.find("worldbody")
    # Keep the unrelated static receptacle outside the manipulation patch.
    for name in ["bin_floor", "wall_0", "wall_1", "wall_2", "wall_3"]:
        geom = world.find(f"./geom[@name='{name}']")
        position = np.fromstring(geom.get("pos"), sep=" ")
        geom.set("pos", scene.fmt(position + [0, 0.48, 0]))
    world.remove(world.find("./body[@name='object']"))
    rng = np.random.default_rng(seed)
    locations = np.array([[0.35, -0.083], [0.35, -0.245], [0.35, -0.165]])
    rng.shuffle(locations)
    locations += rng.uniform(-0.006, 0.006, (3, 2))
    for (name, color), xy in zip(COLORS.items(), locations):
        body = ET.SubElement(
            world, "body", name=name, pos=scene.fmt([*xy, TABLE + EDGE / 2 + 0.001])
        )
        ET.SubElement(body, "freejoint", name=name + "_joint")
        ET.SubElement(
            body,
            "geom",
            name=name,
            type="box",
            size=".025 .025 .025",
            mass="1",
            rgba=color,
            friction="1.5 .005 .0001",
            condim="4",
        )
    return mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode"))


class StackScorer:
    """Private contact-pair and rigid-body evaluation sampled each 2 ms physics tick."""

    def __init__(self, m, d):
        self.m, self.d = m, d
        self.cubes = [m.body(s).id for s in COLORS]
        self.geom = [m.geom(s).id for s in COLORS]
        self.pads = [m.geom("finger_pad_" + str(i)).id for i in (1, 2)]
        self.ids = {*self.geom, *self.pads, m.geom("table").id}
        self.joints = [m.joint(s + "_joint").dofadr[0] for s in COLORS]
        self.pairs = set()
        self.held = set()
        self.stable = 0.0
        self.trace = []

    def sample(self, action, jaw_open, capture):
        m, d = self.m, self.d
        pairs = set()
        for index, c in enumerate(d.contact):
            if c.geom1 not in self.ids or c.geom2 not in self.ids:
                continue
            force = np.zeros(6)
            mj.mj_contactForce(m, d, index, force)
            if force[0] > 1e-5:
                pairs.add(tuple(sorted([m.geom(c.geom1).name, m.geom(c.geom2).name])))
        self.pairs.update(pairs)
        xyz = d.xpos[self.cubes].copy()
        for name, p in zip(COLORS, xyz):
            if (
                p[2] - TABLE > 0.055
                and tuple(sorted(["finger_pad_1", name])) in pairs
                and tuple(sorted(["finger_pad_2", name])) in pairs
            ):
                self.held.add(name)
        self.offsets = np.linalg.norm(np.diff(xyz[:, :2], axis=0), axis=1)
        self.dz = np.diff(xyz[:, 2])
        self.contacts = [
            ("red", "table") in pairs,
            ("green", "red") in pairs,
            ("green", "yellow") in pairs,
        ]
        self.clearance = min(
            mj.mj_geomDistance(m, d, obj, pad, 1.0, None) for obj in self.geom for pad in self.pads
        )
        self.vel = np.array([d.qvel[i : i + 6] for i in self.joints])
        self.speeds = np.linalg.norm(self.vel[:, :3], axis=1)
        self.angular = np.linalg.norm(self.vel[:, 3:], axis=1)
        stable = (
            jaw_open
            and self.clearance > 0.025
            and all(self.contacts)
            and np.all(self.offsets <= 0.010)
            and np.all(abs(self.dz - EDGE) < 0.003)
            and np.all(self.speeds < 0.005)
            and np.all(self.angular < 0.05)
        )
        self.stable = self.stable + scene.DT if stable else 0.0
        self.xyz = xyz
        if capture:
            self.trace.append(
                dict(
                    t=round(d.time, 3),
                    action=action,
                    positions_m=xyz.tolist(),
                    contact_pairs=sorted(pairs),
                )
            )

    def result(self):
        return dict(
            success=bool(self.stable >= 2 and {"green", "yellow"} <= self.held),
            order=["red", "green", "yellow"],
            object_world_xyz_m=self.xyz.tolist(),
            adjacent_xy_offsets_m=self.offsets.tolist(),
            adjacent_center_z_differences_m=self.dz.tolist(),
            red_table_contact=self.contacts[0],
            green_red_contact=self.contacts[1],
            yellow_green_contact=self.contacts[2],
            bilateral_grasps_above_table=sorted(self.held),
            all_observed_contact_pairs=sorted(self.pairs),
            final_linear_speeds_m_s=self.speeds.tolist(),
            final_angular_speeds_rad_s=self.angular.tolist(),
            final_min_pad_clearance_m=self.clearance,
            continuous_stable_s=round(self.stable, 3),
            physics_truth_trace=self.trace,
        )


class StackServo(CartesianServo):
    """For a 50 mm cube, the closing setpoint leaves compliance on both 20 N slides."""

    def drive(self, keys, old, fraction):
        super().drive(keys, old, fraction)
        nominal = self.d.ctrl[self.fingers]
        self.d.ctrl[self.fingers] = 0.0175 + nominal * (0.041 - 0.0175) / 0.041


class StackingEpisode(Episode):
    def __init__(self, seed):
        self.m = create_model(seed)
        self.d = mj.MjData(self.m)
        self.servo = StackServo(self.m, self.d, "box")
        self._evaluator = StackScorer(self.m, self.d)
        self._finished = False
        self._action = "reset"
        self._step_count = 0
        self.renderer = mj.Renderer(self.m, width=WIDTH, height=HEIGHT)
        self.side = mj.MjvCamera()
        self.side.lookat[:] = [0.34, -0.16, 0.885]
        self.side.azimuth, self.side.elevation, self.side.distance = 65, -13, 0.73
        self.overhead = mj.MjvCamera()
        self.overhead.lookat[:] = [*CENTER_XY, TABLE]
        self.overhead.distance, self.overhead.elevation, self.overhead.azimuth = 0.8, -90, 90
        self.overhead.orthographic = 1
        for _ in range(100):
            mj.mj_step(self.m, self.d)
        mj.mj_forward(self.m, self.d)
        self._evaluator.sample("reset", True, True)
        self.instructions = (
            "Stack three 50 mm cubes bottom to top RED, GREEN, YELLOW. Leave red on the table. "
            "Align center offsets to <=10 mm. Use only the two RGB images and hand encoders. "
            "LEFT panel is 400x320 orthographic, not normalized: origin upper left, u right, v down, 1 pixel=1 mm. "
            "Use numbered grid lines to estimate the CENTER of each colored square within 3 pixels. Right panel is a side view. "
            "Cyan cross is encoder-derived jaw midpoint. All heights below are jaw-center millimeters above tabletop. "
            "Choose one JSON action each turn. "
            '{"op":"pick","u":NUMBER,"v":NUMBER,"height_mm":NUMBER,"lift_mm":NUMBER} '
            "moves open jaws above your selected pixel, descends to height_mm, closes, lifts vertically to lift_mm, then returns the image. "
            "For a freestanding 50 mm cube use height_mm 27 and lift_mm 155. "
            '{"op":"align","u":NUMBER,"v":NUMBER,"height_mm":NUMBER} carries horizontally to your selected pixel at the current '
            "height, then vertically to your selected release height, keeping jaws closed. Use height_mm 78 for placing the second cube and 128 for placing the third. "
            "Reobserve the alignment before releasing. "
            '{"op":"release","withdraw_mm":NUMBER} opens in place, withdraws vertically to the specified height (e.g. 175), then parks the open hand at the near-left edge. '
            '{"op":"wait","seconds":2.5} lets the simulation settle, and {"op":"finish"} ends the episode. '
            "Each held-cube move is specified by you. No computer vision lookup, object labels, or grasp detection feed the servo. "
            "Before finishing, withdraw and hold the free-standing stack at rest for two simulated seconds."
        )

    def _image(self):
        image = super()._image()
        # The grid is fixed camera calibration and contains no object-dependent marks.
        draw = ImageDraw.Draw(image, "RGBA")
        for x in range(40, WIDTH, 40):
            draw.line((x, 22, x, HEIGHT), fill=(245, 250, 252, 88))
        for y in range(40, HEIGHT, 40):
            draw.line((28, y, WIDTH - 1, y), fill=(245, 250, 252, 88))
        return image

    def act(self, action):
        if self._finished:
            raise ValueError("Episode is finished")
        op = action.get("op")
        if op in ("wait", "finish"):
            return super().act(action)
        moves = []
        if op in ("pick", "align"):
            u, v = float(action["u"]), float(action["v"])
            height = float(action["height_mm"])
            if not (40 <= u <= 340 and 14 <= v <= 310 and 12 <= height <= 200):
                raise ValueError("Pixel or height outside the calibrated workspace")
            at = dict(op="goto", u=u, v=v)
            if op == "pick":
                lift = float(action["lift_mm"])
                if not height < lift <= 210:
                    raise ValueError("lift_mm must exceed grasp height and be <=210")
                moves = [
                    dict(op="open"),
                    dict(op="goto", height_mm=lift),
                    {**at, "height_mm": lift},
                    {**at, "height_mm": height},
                    dict(op="close"),
                    dict(op="goto", height_mm=lift),
                ]
            else:
                moves = [at, dict(op="goto", height_mm=height)]
        elif op == "release":
            height = float(action["withdraw_mm"])
            if not 80 <= height <= 210:
                raise ValueError("withdraw_mm must be between 80 and 210")
            moves = [
                dict(op="open"),
                dict(op="goto", height_mm=height),
                dict(op="goto", u=151, v=286, height_mm=height),
            ]
        else:
            raise ValueError("Choose pick, align, release, wait, or finish")
        frames = []
        for move in moves:
            frames.extend(super().act(move))
        self._action = op
        return frames

    def score(self):
        return dict(
            version="v2.4",
            engine="MuJoCo " + mj.__version__,
            scene="reduced official G1-D + workbench",
            solver_dt_s=scene.DT,
            policy_finished=self._finished,
            **self._evaluator.result(),
        )


def begin(version, seed):
    if str(version) not in ("v2.4", "2.4"):
        raise ValueError("Stacking version must be v2.4")
    return StackingEpisode(seed)
