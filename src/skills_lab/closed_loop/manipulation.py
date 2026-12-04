"""RGB/proprioception interface for live actions in the reduced G1-D manipulation scenes."""

import itertools
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from paths import ROOT
sys.path.insert(0, str(ROOT / "demo/v2/manipulation"))
import replay as scene

mj = scene.mj
TABLE = scene.TABLE
WIDTH, HEIGHT = 400, 320
CENTER_XY = np.array([0.35, -0.165])
METERS_PER_PIXEL = 0.001
CORNERS = np.array(list(itertools.product([-0.03, 0.03], repeat=3)))


def project(xy):
    return np.array([(WIDTH - 1) / 2, (HEIGHT - 1) / 2]) + (xy - CENTER_XY) * [1000, -1000]


def unproject(u, v):
    return CENTER_XY + np.array([u - (WIDTH - 1) / 2, (HEIGHT - 1) / 2 - v]) * METERS_PER_PIXEL


class Evaluator:
    """Private physics and ground truth; never used by the command interpreter or prompt."""

    def __init__(self, model, data, task, initial, target, inside):
        self.model, self.data, self.task = model, data, task
        self.initial, self.target, self.inside = initial, target, inside
        self.obj = model.geom("block" if task == "box" else "cylinder").id
        self.body = model.body("object").id
        self.pads = [model.geom("finger_pad_" + str(i)).id for i in (1, 2)]
        self.support = "bin_floor" if task == "box" else "table"
        self.lift = -1.0
        self.grasped = False
        self.crossed = False
        self.stable = 0.0
        self.pairs = set()
        self.log = []

    def sample(self, action, jaw_open, last_tick):
        m, d = self.model, self.data
        p = d.xpos[self.body]
        rot = d.xmat[self.body].reshape(3, 3)
        if self.task == "box":
            corners = CORNERS @ rot.T + p
            bottom = corners[:, 2].min()
            margin = (self.inside - abs(corners[:, :2] - self.target)).min()
            inside = margin > 0
        else:
            axis = rot[:, 2]
            bottom = p[2] - 0.175 * abs(axis[2]) - 0.018 * np.linalg.norm(axis[:2])
            margin = 0.05 - np.linalg.norm(p[:2] - self.target)
            inside = margin >= 0
        relative = bottom - TABLE
        self.lift = max(self.lift, relative)
        contacts = set()
        for index, c in enumerate(d.contact):
            if self.obj not in (c.geom1, c.geom2):
                continue
            force = np.zeros(6)
            mj.mj_contactForce(m, d, index, force)
            if force[0] > 1e-5:
                other = c.geom2 if c.geom1 == self.obj else c.geom1
                contacts.add(m.geom(other).name)
        self.pairs.update(contacts)
        if relative > 0.05 and {"finger_pad_1", "finger_pad_2"} <= contacts:
            self.grasped = True
        if self.task == "box" and inside and relative > 0.10 and self.grasped:
            self.crossed = True
        gap = min(mj.mj_geomDistance(m, d, self.obj, pad, 1.0, None) for pad in self.pads)
        adr = m.joint("object_joint").dofadr[0]
        velocity = d.qvel[adr : adr + 6]
        stable = (
            self.grasped
            and inside
            and jaw_open
            and gap > 0.025
            and self.support in contacts
            and np.linalg.norm(velocity[:3]) < 0.005
            and np.linalg.norm(velocity[3:]) < 0.05
        )
        self.stable = self.stable + scene.DT if stable else 0.0
        self.final = dict(
            object_xyz_m=p.tolist(),
            target_margin_m=float(margin),
            pad_gap_m=float(gap),
            support_contact=self.support in contacts,
            inside=bool(inside),
        )
        if last_tick:
            self.log.append(
                dict(
                    time_s=round(d.time, 3),
                    action=action,
                    object_xyz_m=p.tolist(),
                    object_quat_wxyz=d.xquat[self.body].tolist(),
                    support=self.support in contacts,
                    contacts=sorted(contacts),
                    bottom_above_table_m=float(relative),
                )
            )

    def result(self):
        return dict(
            success=bool(
                self.stable >= 1 and self.grasped and (self.task != "box" or self.crossed)
            ),
            bilateral_contact_during_lift=self.grasped,
            maximum_lift_m=float(self.lift),
            crossed_above_rim=self.crossed if self.task == "box" else None,
            continuous_stable_s=round(self.stable, 3),
            contact_partners=sorted(self.pairs),
            initial_object_xy_m=self.initial.tolist(),
            target_xy_m=self.target.tolist(),
            **self.final,
            physics_truth_trace=self.log,
        )


class CartesianServo:
    """Accepts Cartesian requests and gripper aperture; reads only arm/gripper encoders."""

    def __init__(self, model, data, task):
        self.m, self.d = model, data
        self.ik = mj.MjData(model)
        self.q = np.array([model.joint("right_" + s + "_joint").qposadr[0] for s in scene.ARM])
        self.v = np.array([model.joint("right_" + s + "_joint").dofadr[0] for s in scene.ARM])
        self.acts = [model.actuator("right_" + s + "_joint").id for s in scene.ARM]
        self.fingers = [model.actuator(f"right_dex1_finger_joint_{i}").id for i in (1, 2)]
        self.fq = [model.joint(f"right_dex1_finger_joint_{i}").qposadr[0] for i in (1, 2)]
        self.site = model.site("grasp").id
        self.orient = scene.Rotation.from_euler(
            "y", 45 if task == "box" else 0, degrees=True
        ).as_matrix()
        self.ik.qpos[self.q] = (
            [0.23, -0.94, -0.12, -0.51, 1.3, 0.91, -0.46]
            if task == "box"
            else [0.58, -1.38, 0.17, -0.75, 0.95, -0.41, -0.67]
        )
        self.goal = np.array([0.302, -0.285, TABLE + (0.14 if task == "box" else 0.20)])
        self.aperture = 0.041
        joints, _ = scene.solve(model, self.ik, self.q, self.v, self.goal, self.orient)
        data.qpos[self.q] = joints
        data.qpos[self.fq] = self.aperture
        data.ctrl[self.acts] = joints
        data.ctrl[self.fingers] = self.aperture

    def public(self):
        # FK uses a separate model data instance, populated only with arm encoders.
        self.ik.qpos[self.q] = self.d.qpos[self.q]
        mj.mj_forward(self.m, self.ik)
        grip = self.ik.site_xpos[self.site].copy()
        pixel = project(grip[:2])
        return dict(
            grip_overhead_pixel=[round(x, 1) for x in pixel],
            grip_height_mm=round((grip[2] - TABLE) * 1000, 1),
            finger_slide_mm=np.round(self.d.qpos[self.fq] * 1000, 2).tolist(),
            arm_joint_radians=np.round(self.d.qpos[self.q], 4).tolist(),
        )

    def prepare(self, end, aperture):
        before = self.goal.copy()
        self.ik.qpos[self.q] = self.d.qpos[self.q]
        keys = [self.d.ctrl[self.acts].copy()]
        for k in range(1, 11):
            p = before + (end - before) * k / 10
            q, _ = scene.solve(self.m, self.ik, self.q, self.v, p, self.orient)
            keys.append(q)
        old = self.aperture
        self.goal, self.aperture = end.copy(), aperture
        return np.array(keys), old

    def drive(self, keys, old, fraction):
        s = fraction**2 * (3 - 2 * fraction)
        k = min(9, int(s * 10))
        self.d.ctrl[self.acts] = keys[k] + (keys[k + 1] - keys[k]) * (10 * s - k)
        self.d.ctrl[self.fingers] = old + (self.aperture - old) * s


class Episode:
    fps = 10

    def __init__(self, task, seed):
        self.task = task
        rng = np.random.default_rng(seed)
        m, initial, center, inside = scene.model_for(
            task, rng.uniform([-0.018, -0.016], [0.018, 0.016]), scene.load_surface(task)
        )
        shift = rng.uniform([-0.014, -0.01], [0.014, 0.01])
        for name in (
            ["target"]
            if task == "cylinder"
            else ["bin_floor", "wall_0", "wall_1", "wall_2", "wall_3"]
        ):
            m.geom_pos[m.geom(name).id, :2] += shift
        self.m, self.d = m, mj.MjData(m)
        self.servo = CartesianServo(m, self.d, task)
        self._evaluator = Evaluator(m, self.d, task, initial, center + shift, inside)
        self._finished = False
        self._action = "reset"
        self._step_count = 0
        self.renderer = mj.Renderer(m, width=WIDTH, height=HEIGHT)
        self.side = mj.MjvCamera()
        self.side.lookat[:] = [0.30, -0.16, 0.95]
        self.side.azimuth, self.side.elevation, self.side.distance = 54, -17, 0.83
        self.overhead = mj.MjvCamera()
        self.overhead.lookat[:] = [*CENTER_XY, TABLE]
        self.overhead.distance, self.overhead.elevation, self.overhead.azimuth = 0.8, -90, 90
        self.overhead.orthographic = 1
        mj.mj_forward(m, self.d)
        for _ in range(100):
            mj.mj_step(m, self.d)
        mj.mj_forward(m, self.d)
        self._evaluator.sample("reset", True, True)
        desc = (
            "Place the upright dark metal cylinder on the green circular target. The cylinder is 350 mm tall and 36 mm wide. "
            "A horizontal pinch near height 160 mm works. Lift its bottom >=50 mm. After placement slide open jaws horizontally away from the cylinder."
            if task == "cylinder"
            else "Place the red 60 mm cube into the yellow box. Rim height is 100 mm. A pinch near height 34 mm works. Lift until the cube bottom clears the rim. The box floor is 4 mm above the table."
        )
        self.instructions = (
            desc
            + " Use only the observed images and encoders. Image is 800x320. Left 400x320 panel is an orthographic overhead view; "
            "pixel u increases right and v down; 1 pixel = 1 mm. Right panel provides a perspective view. "
            "A cyan cross shows encoder-derived jaw midpoint; its coordinates are also in proprioception. "
            'Return exactly one action per turn. Cartesian motion uses {"op":"goto","u":200,"v":160,"height_mm":120}; '
            "omit u,v together to keep commanded XY, or omit height_mm to keep height. All pixels are LEFT-panel pixels, "
            "heights are jaw-center above tabletop. Each goto linearly interpolates from the previous commanded position. "
            'Separate high horizontal transfers from descents. Additional actions are {"op":"close"}, {"op":"open"}, '
            '{"op":"wait","seconds":1.4}, {"op":"finish"}. Close and open take 0.8 s. '
            "Withdraw at least 25 mm from the released object and let it rest for at least 1 s before finish. This is a simulation."
        )

    def _image(self):
        r = self.renderer
        r.update_scene(self.d, camera=self.overhead)
        for c in r.scene.camera:
            c.pos[:] = [*CENTER_XY, 1.65]
            c.forward[:] = [0, 0, -1]
            c.up[:] = [0, 1, 0]
            c.orthographic = 1
            c.frustum_top = 0.160
            c.frustum_bottom = -0.160
            c.frustum_center = 0
            c.frustum_width = 0
        top = Image.fromarray(r.render())
        r.update_scene(self.d, camera=self.side)
        side = Image.fromarray(r.render())
        frame = Image.new("RGB", (WIDTH * 2, HEIGHT))
        frame.paste(top, (0, 0))
        frame.paste(side, (WIDTH, 0))
        draw = ImageDraw.Draw(frame)
        for x in range(40, WIDTH, 40):
            draw.line((x, 0, x, 6), fill="white")
            draw.text((x - 8, 6), str(x), fill="white", stroke_width=1, stroke_fill="#303030")
        for y in range(40, HEIGHT, 40):
            draw.line((0, y, 6, y), fill="white")
            draw.text((8, y - 6), str(y), fill="white", stroke_width=1, stroke_fill="#303030")
        u, v = self.servo.public()["grip_overhead_pixel"]
        for dx, dy in ((1, 0), (0, 1)):
            draw.line((u - 8 * dx, v - 8 * dy, u - 3 * dx, v - 3 * dy), fill="#5fffff", width=2)
            draw.line((u + 3 * dx, v + 3 * dy, u + 8 * dx, v + 8 * dy), fill="#5fffff", width=2)
        draw.text(
            (WIDTH + 8, 8),
            f"SIDE   |   {self._action}   |   {self.d.time:.1f} s",
            fill="white",
            stroke_width=1,
            stroke_fill="#303030",
        )
        return frame

    def observe(self):
        return self._image(), dict(sim_time_s=round(self.d.time, 3), **self.servo.public())

    def act(self, action):
        if self._finished:
            raise ValueError("Episode is finished")
        op = action.get("op")
        if op not in ("goto", "close", "open", "wait", "finish"):
            raise ValueError("Unknown op")
        end = self.servo.goal.copy()
        aperture = self.servo.aperture
        self._action = op
        if op == "finish":
            self._finished = True
            return [self._image()]
        if op == "goto":
            if ("u" in action) != ("v" in action):
                raise ValueError("u and v must be given together")
            if "u" in action:
                end[:2] = unproject(float(action["u"]), float(action["v"]))
            if "height_mm" in action:
                end[2] = TABLE + float(action["height_mm"]) / 1000
            if not np.isfinite(end).all() or not (
                0.19 <= end[0] <= 0.49
                and -0.33 <= end[1] <= 0.001
                and TABLE + 0.012 <= end[2] <= TABLE + 0.30
            ):
                raise ValueError("Requested pose outside workspace")
            duration = max(0.65, np.linalg.norm(end - self.servo.goal) / 0.11)
        elif op == "wait":
            duration = float(action.get("seconds", 1.3))
            if not 0.1 <= duration <= 4:
                raise ValueError("Wait must be 0.1 to 4 s")
        else:
            aperture = 0 if op == "close" else 0.041
            duration = 0.8
        keys, old = self.servo.prepare(end, aperture)
        frames = []
        ticks_per_frame = round(1 / (self.fps * scene.DT))
        ticks = max(1, int(np.ceil(duration * self.fps))) * ticks_per_frame
        for i in range(ticks):
            self.servo.drive(keys, old, (i + 1) / ticks)
            mj.mj_step(self.m, self.d)
            mj.mj_forward(self.m, self.d)
            capture = (i + 1) % ticks_per_frame == 0
            self._evaluator.sample(op, aperture > 0.038, capture)
            if capture:
                frames.append(self._image())
        self._step_count += 1
        return frames

    def score(self):
        return dict(
            version="v2.1" if self.task == "cylinder" else "v2.3",
            issued_actions=self._step_count,
            policy_finished=self._finished,
            **self._evaluator.result(),
        )

    def close(self):
        self.renderer.close()


def begin(version, seed):
    aliases = {
        "v2.1": "cylinder",
        "2.1": "cylinder",
        "cylinder": "cylinder",
        "v2.3": "box",
        "2.3": "box",
        "box": "box",
    }
    return Episode(aliases[str(version)], seed)
