"""Live RGB-to-action 19-line Gomoku, with private board/contact scoring."""

import json
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from manipulation import CartesianServo, TABLE, scene, mj
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from skills.g1d_gomoku.src import gomoku_engine as rules

PITCH = 0.014
ORIGIN = np.array([0.228, -0.015])
SURFACE = TABLE + 0.016
RADIUS = 0.0055
HALF_H = 0.0034
RACK = np.array([[0.330, -0.294], [0.357, -0.294], [0.384, -0.294]])
HOME = np.array([0.282, -0.296, TABLE + 0.117])
W, H = 480, 384
TOP_CENTER = np.array([0.350, -0.153])
SCALE = 0.00086
FONT = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 13)
FONT_BIG = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 16)


def rack_layout(version):
    return (
        RACK if version == "v3.1" else np.array([[0.294, -0.286], [0.312, -0.286], [0.330, -0.286]])
    )


def xy(rc):
    r, c = rc
    return ORIGIN + [(c - 1) * PITCH, -(r - 1) * PITCH]


def uv(point):
    return tuple((np.array(point) - TOP_CENTER) / [SCALE, -SCALE] + [(W - 1) / 2, (H - 1) / 2])


def board_array(black, white):
    a = [[0] * 19 for _ in range(19)]
    for color, stones in enumerate([black, white], 1):
        for r, c in stones:
            a[r - 1][c - 1] = color
    return a


def threats(a, color):
    return sorted((r + 1, c + 1) for r, c in rules.winning_moves(a, color))


def coords(value):
    if not isinstance(value, list):
        raise ValueError("Coordinates must be a list of [row,column] pairs")
    out = []
    for pair in value:
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or any(type(x) != int or not 1 <= x <= 19 for x in pair)
        ):
            raise ValueError("Use [row,column] integer pairs numbered 1 through 19")
        out.append(tuple(pair))
    if len(set(out)) != len(out):
        raise ValueError("Duplicate coordinate")
    return sorted(out)


def position(version, rng):
    row = int(rng.integers(8, 13))
    c = int(rng.integers(7, 10))
    if version == "v3.1":
        # Four with an internal, unique winning gap. Both colors have made four moves.
        gap = int(rng.choice([1, 2, 3]))
        black = [(row, c + i) for i in range(5) if i != gap]
        white = [(row - 3, c - 2), (row - 2, c + 2), (row + 3, c), (row + 3, c + 4)]
    else:
        white = [(row, c + i) for i in range(4)]
        black = [(row, c - 1), (row - 3, c), (row + 3, c + 2), (row - 2, c + 3)]
    return sorted(black), sorted(white)


def camera_axes(forward):
    forward = np.asarray(forward, dtype=float)
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0, 0, 1])
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    return scene.fmt([*right, *up])


def make_model(version, seed):
    rng = np.random.default_rng(seed)
    rack = rack_layout(version)
    black, white = position(version, rng)
    rules.validate_black_turn(board_array(black, white))
    assert len(threats(board_array(black, white), 1 if version == "v3.1" else 2)) == 1
    original, *_ = scene.model_for("box", (0.0, 0.0), scene.load_surface("box"))
    with tempfile.TemporaryDirectory() as folder:
        f = Path(folder) / "fixture.xml"
        mj.mj_saveLastXML(str(f), original)
        tree = ET.parse(f).getroot()
    world = tree.find("worldbody")
    world.remove(world.find("./body[@name='object']"))
    for name in ["bin_floor", "wall_0", "wall_1", "wall_2", "wall_3"]:
        world.remove(world.find(f"./geom[@name='{name}']"))
    for i in (1, 2):
        pad = world.find(f".//geom[@name='finger_pad_{i}']")
        pad.set("size", ".0030 .0014 .0030")
        pad.set("rgba", ".12 .37 .47 1")
    for side, forward, pos in [
        ("right", [0.080, 0, -0.078], [0.078, 0, 0.078]),
        ("left", [0.095, -0.30, -0.19], [0.04, -0.015, 0.07]),
    ]:
        wrist = world.find(f".//body[@name='{side}_wrist_yaw_link']")
        ET.SubElement(
            wrist,
            "camera",
            name=side + "_wrist",
            pos=scene.fmt(pos),
            xyaxes=camera_axes(forward),
            fovy="77",
        )
    ET.SubElement(
        world,
        "camera",
        name="right_high",
        pos=".68 -.47 1.45",
        xyaxes=camera_axes([-0.33, 0.32, -0.61]),
        fovy="31",
    )
    ET.SubElement(
        world, "camera", name="left_high", pos=".35 -.153 1.65", xyaxes="1 0 0 0 1 0", fovy="22"
    )

    def geom(name, pos, size, rgba, collision=True):
        attrs = dict(name=name, type="box", pos=scene.fmt(pos), size=scene.fmt(size), rgba=rgba)
        if not collision:
            attrs.update(contype="0", conaffinity="0")
        ET.SubElement(world, "geom", **attrs)

    center = xy((10, 10))
    half = PITCH * 9
    geom("board", [*center, SURFACE - 0.008], [half + 0.008, half + 0.008, 0.008], ".92 .69 .38 1")
    for i in range(1, 20):
        geom(
            f"row{i}",
            [center[0], xy((i, 1))[1], SURFACE + 0.00004],
            [half, 0.00035, 0.00004],
            ".15 .095 .035 1",
            False,
        )
        geom(
            f"col{i}",
            [xy((1, i))[0], center[1], SURFACE + 0.00004],
            [0.00035, half, 0.00004],
            ".15 .095 .035 1",
            False,
        )
    geom("supply", [*rack[1], SURFACE - 0.004], [0.045, 0.010, 0.004], ".39 .61 .67 1")
    names = {}

    def stone(name, p, z, color):
        b = ET.SubElement(world, "body", name=name, pos=scene.fmt([*p, z]))
        ET.SubElement(b, "freejoint", name=name + "_joint")
        ET.SubElement(
            b,
            "geom",
            name=name,
            type="cylinder",
            size=scene.fmt([RADIUS, HALF_H]),
            mass=".007",
            rgba=".028 .032 .041 1" if color == 1 else ".99 .99 .98 1",
            friction="1.3 .003 .0001",
            condim="4",
            solref=".007 1",
        )
        names[name] = color

    for color, cells in [(1, black), (2, white)]:
        for j, cell in enumerate(cells):
            stone(f"old_{color}_{j}", xy(cell), SURFACE + HALF_H + 0.0001, color)
    slots = [0] if version == "v3.1" else [0, 1, 2]
    rng.shuffle(slots)
    for slot in slots:
        stone(
            f"reserve_{slot + 1}",
            rack[slot] + rng.uniform(-0.0006, 0.0006, 2),
            SURFACE + HALF_H + 0.0001,
            1,
        )
    if version == "v3.2":
        for i in range(2):
            # Waiting opponent stones rest on a separate off-board table region.
            stone(f"opponent_{i}", [0.65, 0.3 + i * 0.03], TABLE + HALF_H + 0.0001, 2)
    return mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode")), names, (black, white)


class Gomoku:
    fps = 10

    def __init__(self, version, seed):
        self.version = version
        self.seed = seed
        self.m, self.names, self.initial = make_model(version, seed)
        self.d = mj.MjData(self.m)
        self.servo = CartesianServo(self.m, self.d, "box")
        self.servo.goal = HOME.copy()
        q, _ = scene.solve(
            self.m, self.servo.ik, self.servo.q, self.servo.v, HOME, self.servo.orient
        )
        self.d.qpos[self.servo.q] = q
        self.d.ctrl[self.servo.acts] = q
        self.renderer = mj.Renderer(self.m, width=W, height=H)
        self.opt = mj.MjvOption()
        self.opt.geomgroup[3] = 0
        self.state = "read"
        self.round = 1
        self.turns = []
        self.opponent_events = []
        self.label = "Home"
        self.current = None
        self.closed = False
        self.held = set()
        self.stable = 0.0
        self.pairs = set()
        self.frames_log = []
        self.homeq = q.copy()
        self.previous = None
        self.old_ok = True
        self.grip_ids = [self.m.geom(f"finger_pad_{i}").id for i in [1, 2]]
        self.gids = {self.m.geom(name).id: name for name in self.names}
        self.scores = []
        self.gripped = False
        self._goto_home_init()
        self.instructions = (
            "Four live RGB views. The large top-left LEFT HIGH view gives the 19x19 grid. Row 1 is top; column 1 is left. "
            "Numbers above and left label EVERY intersection axis from 1 to 19. Only circular black or white stones ON THE BOARD count. "
            "Supply wells S1,S2,S3 are below the board, outside play. Right high is top-right, wrist views below. "
            "Black moves first; 5 contiguous black stones in any direction wins. Select your move yourself; prioritize your win, then block any immediate white win. "
            'Actions: first {"op":"read","black":[[row,col],...],"white":[[row,col],...],"move":[row,col]} reporting EVERY placed board stone. '
            'Next {"op":"pick","slot":1,"height_mm":4} selects an occupied visible supply well; height is jaw center above support. '
            'After seeing lift, {"op":"align","row":N,"col":N,"height_mm":6} sends the held stone over the exact calibrated intersection you selected, down to release height. '
            'Examine the new wrist image then explicitly command {"op":"release"}; this opens and returns to home, waits 1.2 seconds. '
            'Then {"op":"confirm","black":[...],"white":[...],"terminal":true/false} must report the COMPLETE observed post-move board. '
            'If five in a row, or after completing the required number of black turns, issue {"op":"finish"}. '
            'Otherwise for the 3-turn task issue {"op":"next"} to request the simulated white opponent turn, and read the new board. '
            "There is no automatic rule correction or coordinate lookup from stone identity. Only integers 1..19. "
            "The numeric axes on LEFT HIGH are the ground-plane board calibration. If no immediate win or four to block, play a legal empty point near center."
        )

    def _goto_home_init(self):
        for _ in range(150):
            mj.mj_step(self.m, self.d)
        mj.mj_forward(self.m, self.d)
        self.previous = self.physical()[0]

    def physical(self):
        by = {}
        colors = [[], []]
        err = {}
        for name, color in self.names.items():
            p = self.d.xpos[self.m.body(name).id]
            col = int(round((p[0] - ORIGIN[0]) / PITCH)) + 1
            row = int(round((ORIGIN[1] - p[1]) / PITCH)) + 1
            if not (1 <= row <= 19 and 1 <= col <= 19 and abs(p[2] - (SURFACE + HALF_H)) < 0.002):
                continue
            distance = float(np.linalg.norm(p[:2] - xy((row, col))))
            if distance > PITCH * 0.49:
                continue
            by[name] = (row, col)
            colors[color - 1].append((row, col))
            err[name] = distance
        return by, [sorted(x) for x in colors], err

    def shot(self, cam):
        r = self.renderer
        r.update_scene(self.d, camera=cam, scene_option=self.opt)
        if cam == "left_high":
            for c in r.scene.camera:
                c.orthographic = 1
                c.frustum_top = H * SCALE / 2
                c.frustum_bottom = -H * SCALE / 2
                c.frustum_center = 0
                c.frustum_width = 0
        return Image.fromarray(r.render())

    def image(self):
        img = Image.new("RGB", (W * 2, H + 224), "#20282e")
        left = self.shot("left_high")
        dr = ImageDraw.Draw(left)
        for i in range(1, 20):
            u, v = uv(xy((1, i)))
            dr.text(
                (u, v - 10),
                str(i),
                font=FONT,
                anchor="mb",
                fill="white",
                stroke_width=2,
                stroke_fill="#394750",
            )
            u, v = uv(xy((i, 1)))
            dr.text(
                (u - 11, v),
                str(i),
                font=FONT,
                anchor="rm",
                fill="white",
                stroke_width=2,
                stroke_fill="#394750",
            )
        for i, p in enumerate(rack_layout(self.version), 1):
            u, v = uv(p)
            dr.text(
                (u, v + 11),
                f"S{i}",
                font=FONT,
                anchor="mt",
                fill="white",
                stroke_width=1,
                stroke_fill="#36475a",
            )
        img.paste(left, (0, 0))
        img.paste(self.shot("right_high"), (W, 0))
        for i, side in enumerate(["left", "right"]):
            wrist = self.shot(side + "_wrist").resize((W, 224))
            img.paste(wrist, (W * i, H))
        dr = ImageDraw.Draw(img)
        for (u, v), label in [
            ((3, 2), "LEFT HIGH"),
            ((W + 3, 2), "RIGHT HIGH"),
            ((3, H + 2), "LEFT WRIST"),
            ((W + 3, H + 2), "RIGHT WRIST"),
        ]:
            dr.text(
                (u, v), label, font=FONT_BIG, fill="white", stroke_width=2, stroke_fill="#263643"
            )
        dr.text(
            (W + 5, H - 22),
            self.label,
            font=FONT,
            fill="white",
            stroke_width=2,
            stroke_fill="#263643",
        )
        return img

    def observe(self):
        return self.image(), dict(
            phase=self.state,
            turn=self.round,
            sim_time_s=round(self.d.time, 3),
            finger_slide_mm=np.round(self.d.qpos[self.servo.fq] * 1000, 2).tolist(),
            joint_radians=np.round(self.d.qpos[self.servo.q], 4).tolist(),
        )

    def sample(self, capture):
        contacts = {name: set() for name in self.names}
        for i, c in enumerate(self.d.contact):
            if c.geom1 not in self.gids and c.geom2 not in self.gids:
                continue
            w = np.zeros(6)
            mj.mj_contactForce(self.m, self.d, i, w)
            if w[0] <= 1e-6:
                continue
            for a, b in [(c.geom1, c.geom2), (c.geom2, c.geom1)]:
                if a in self.gids:
                    contacts[self.gids[a]].add(self.m.geom(b).name)
        for name, pairs in contacts.items():
            if (
                name.startswith("reserve")
                and {"finger_pad_1", "finger_pad_2"} <= pairs
                and self.d.xpos[self.m.body(name).id, 2] > SURFACE + HALF_H + 0.012
            ):
                self.held.add(name)
        if self.current is not None and self.state == "return":
            by, _, err = self.physical()
            new = set(by) - set(self.previous)
            self.old_ok &= all(by.get(k) == v for k, v in self.previous.items())
            if len(new) == 1:
                n = next(iter(new))
                idx = self.m.joint(n + "_joint").dofadr[0]
                velocity = self.d.qvel[idx : idx + 6]
                settled = (
                    "board" in contacts[n]
                    and np.linalg.norm(velocity[:3]) < 0.004
                    and np.linalg.norm(velocity[3:]) < 0.08
                    and all(
                        np.linalg.norm(
                            self.d.qvel[
                                self.m.joint(k + "_joint").dofadr[0] : self.m.joint(
                                    k + "_joint"
                                ).dofadr[0]
                                + 3
                            ]
                        )
                        < 0.004
                        for k in self.previous
                    )
                    and np.max(abs(self.d.qpos[self.servo.q] - self.homeq)) < 0.055
                )
                self.stable = self.stable + scene.DT if settled else 0.0
            else:
                self.stable = 0.0
        if capture:
            self.frames_log.append(
                dict(
                    t=round(self.d.time, 3),
                    phase=self.label,
                    stone_positions={
                        k: np.round(self.d.xpos[self.m.body(k).id], 5).tolist() for k in self.names
                    },
                    reserve_contact_pairs={
                        k: sorted(v) for k, v in contacts.items() if k.startswith("reserve")
                    },
                )
            )

    def motion(self, dest, aperture, seconds, label):
        self.label = label
        keys, old = self.servo.prepare(dest, aperture)
        n = int(np.ceil(seconds * self.fps)) * 50
        frames = []
        for k in range(n):
            self.servo.drive(keys, old, (k + 1) / n)
            mj.mj_step(self.m, self.d)
            mj.mj_forward(self.m, self.d)
            cap = (k + 1) % 50 == 0
            self.sample(cap)
            if cap:
                frames.append(self.image())
        return frames

    def waypoint(self, p, z):
        return np.array([*p, SURFACE + z])

    def act(self, a):
        op = a.get("op")
        if op == "finish":
            self.closed = True
            self.label = "Finished"
            return [self.image()]
        if self.closed:
            raise ValueError("Finished")
        if op == "read" and self.state == "read":
            self.current = dict(
                black=coords(a["black"]), white=coords(a["white"]), move=coords([a["move"]])[0]
            )
            self.current["observed_before"] = self.physical()[1]
            self.previous = self.physical()[0]
            self.held.clear()
            self.old_ok = True
            self.stable = 0.0
            self.state = "pick"
            self.label = "Astra board read and move"
            return [self.image()]
        if op == "pick" and self.state == "pick":
            slot = a["slot"]
            h = float(a["height_mm"]) / 1000
            if type(slot) != int or not 1 <= slot <= 3 or not 0.002 <= h <= 0.009:
                raise ValueError("Supply well 1..3; grasp height 2..9 mm")
            p = rack_layout(self.version)[slot - 1]
            self.current["slot"] = slot
            frames = self.motion(self.waypoint(p, 0.065), 0.018, 1.2, "Approach supply")
            frames += self.motion(self.waypoint(p, h), 0.018, 0.9, "Descend at selected well")
            frames += self.motion(self.waypoint(p, h), 0, 0.7, "Close Dex1")
            frames += self.motion(self.waypoint(p, 0.064), 0, 1.0, "Lift from supply")
            self.state = "align"
            return frames
        if op == "align" and self.state in ("align", "release"):
            rc = coords([[a["row"], a["col"]]])[0]
            h = float(a["height_mm"]) / 1000
            if not 0.003 <= h <= 0.012:
                raise ValueError("Release-height range 3..12 mm")
            self.current["aim"] = rc
            frames = self.motion(
                self.waypoint(xy(rc), 0.064), 0, 1.4, "Carry to Astra intersection"
            )
            frames += self.motion(self.waypoint(xy(rc), h), 0, 1.0, "Wrist release preview")
            self.state = "release"
            return frames
        if op == "release" and self.state == "release":
            self.state = "return"
            p = self.servo.goal.copy()
            f = self.motion(p, 0.006, 0.35, "Astra authorizes release")
            f += self.motion(p + [0, 0, 0.035], 0.006, 0.65, "Withdraw vertically")
            f += self.motion(HOME, 0.018, 1.2, "Return home")
            f += self.motion(HOME, 0.018, 1.5, "Home verification")
            self.state = "confirm"
            return f
        if op == "confirm" and self.state == "confirm":
            after = coords(a["black"]), coords(a["white"])
            if type(a["terminal"]) != bool:
                raise ValueError("terminal must be true or false")
            by, colors, errors = self.physical()
            new = set(by) - set(self.previous)
            name = next(iter(new)) if len(new) == 1 else None
            initial = self.current["observed_before"]
            b = board_array(*initial)
            move = self.current["move"]
            r, c = move
            wins = threats(b, 1)
            blocks = threats(b, 2)
            actualwin = bool(rules.winners(board_array(*colors)))
            check = dict(
                read_before=[self.current["black"], self.current["white"]] == initial,
                read_after=list(after) == colors,
                legal=b[r - 1][c - 1] == 0 and not rules.winners(b),
                rule_choice=(move in wins if wins else move in blocks if blocks else True),
                declared_matches_physical=name is not None
                and by[name] == move
                and self.current["aim"] == move,
                board_only_addition=len(new) == 1
                and self.old_ok
                and all(by.get(k) == v for k, v in self.previous.items()),
                one_grasp=len(self.held) == 1 and name in self.held,
                accurate=name is not None and errors[name] <= PITCH * 0.25,
                stable=self.stable >= 1,
                returned_home=float(np.max(abs(self.d.qpos[self.servo.q] - self.homeq))) < 0.055,
                terminal_read=a["terminal"] == actualwin,
            )
            self.scores.append(
                dict(
                    turn=self.round,
                    checks=check,
                    passed=all(check.values()),
                    declared_move=move,
                    winning_points=wins,
                    mandatory_defenses=blocks,
                    actual_after=colors,
                    reported_after=after,
                    winning_after=actualwin,
                    observed_old_board=initial,
                    reported_old_board=[self.current["black"], self.current["white"]],
                    error_m=errors.get(name),
                    error_grid=errors[name] / PITCH if name else None,
                    stable_s=round(self.stable, 3),
                    lifted_stones=sorted(self.held),
                    selected_slot=self.current["slot"],
                    physical_new_stone=name,
                    home_max_joint_error_rad=float(
                        np.max(abs(self.d.qpos[self.servo.q] - self.homeq))
                    ),
                )
            )
            self.state = (
                "finish" if self.version == "v3.1" or self.round >= 3 or a["terminal"] else "next"
            )
            self.label = "Astra post-move board read"
            return [self.image()]
        if op == "next" and self.state == "next":
            # The opponent is a separate simulator actor. Its white piece is spawned
            # above a legal empty intersection and falls under gravity in a labelled clip.
            by, colors, _ = self.physical()
            b = board_array(*colors)
            if rules.winners(b):
                raise ValueError("Game over")
            options = [(r, c) for r in range(5, 16) for c in range(5, 16) if b[r - 1][c - 1] == 0]
            rng = np.random.default_rng(self.seed * 17 + self.round)
            choice = options[int(rng.integers(len(options)))]
            name = f"opponent_{self.round - 1}"
            j = self.m.joint(name + "_joint")
            q = j.qposadr[0]
            v = j.dofadr[0]
            self.d.qpos[q : q + 7] = [*xy(choice), SURFACE + HALF_H + 0.012, 1, 0, 0, 0]
            self.d.qvel[v : v + 6] = 0
            self.opponent_events.append(
                dict(
                    after_black_turn=self.round,
                    white_intersection=choice,
                    source="simulated seeded legal opponent",
                )
            )
            f = self.motion(HOME, 0.018, 0.75, "OPPONENT: white drop and settle")
            self.round += 1
            self.current = None
            self.state = "read"
            return f
        raise ValueError("Expected " + self.state + " action; got " + str(op))

    def score(self):
        required = 1 if self.version == "v3.1" else 3
        return dict(
            success=bool(
                len(self.scores) == required
                and all(x["passed"] for x in self.scores)
                and (
                    self.scores[-1]["winning_after"]
                    if required == 1
                    else bool(self.scores[0]["mandatory_defenses"])
                )
            ),
            version=self.version,
            completed_turns=len(self.scores),
            turns=self.scores,
            opponent_events=self.opponent_events,
            initial_board=self.initial,
            physics_dt_s=scene.DT,
            grid_spacing_m=PITCH,
            stone_radius_m=RADIUS,
            stone_thickness_m=2 * HALF_H,
            right_pad_half_extents_m=[0.003, 0.0014, 0.003],
            notes="Reduced MuJoCo workcell, orthographic calibrated left high camera and perspective right high and two wrist-mounted cameras. Narrow solid Dex1 fingertip pads. Operator release confirmation is replaced by explicit Astra release after a new wrist image. Opponent pieces are inserted above a legal intersection and settle physically.",
            physics_samples=self.frames_log,
        )

    def close(self):
        self.renderer.close()


def begin(version, seed):
    if version not in ("v3.1", "v3.2"):
        raise ValueError(version)
    return Gomoku(version, seed)
