"""Live G1-D Xiangqi fixture. Board truth and rules are isolated in the post-run scorer."""

import hashlib
import io
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial.transform import Rotation

from manipulation import mj, scene, TABLE

ROOT = scene.ROOT
STEP = 0.024
FILES = "abcdefghi"
RADIUS = 0.010
PIECE_HEIGHT = 0.020
CODES = {"K": "帅", "k": "将", "R": "车", "r": "車", "P": "兵", "p": "卒"}
HANDS = {"left": 1, "right": -1}
H = 384
W = 384
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
ASCII = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def coord(cell, hand):
    """Fixed calibrated docking jig. This mapping never consults a simulated piece or board pose."""
    if hand not in HANDS:
        raise ValueError("hand must be left or right")
    if cell == "discard":
        return np.array([0.362, HANDS[hand] * 0.304])
    if not isinstance(cell, str) or not re.fullmatch("[a-i][0-9]", cell):
        raise ValueError("square must be a0..i9")
    return np.array(
        [
            0.365 + (int(cell[1]) - 4.5) * STEP,
            0.155 * HANDS[hand] - (FILES.index(cell[0]) - 4) * STEP,
        ]
    )


def material(asset, key, im, assets):
    buf = io.BytesIO()
    im.transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(buf, format="PNG")
    assets[key + ".png"] = buf.getvalue()
    ET.SubElement(asset, "texture", name=key, type="2d", file=key + ".png")
    ET.SubElement(
        asset, "material", name=key, texture=key, texuniform="false", specular="0", shininess="0"
    )


def plate(asset, parent, name, mat, center, width, height):
    """Texture-mapped wafer, with printed image right=-world Y and up=+world X."""
    pts = []
    uv = []
    for z in (-0.00005, 0.0):
        for x, y, u, v in [
            (-height / 2, width / 2, 0, 0),
            (-height / 2, -width / 2, 1, 0),
            (height / 2, -width / 2, 1, 1),
            (height / 2, width / 2, 0, 1),
        ]:
            pts.extend([x, y, z])
            uv.extend([u, v])
    faces = [
        4,
        5,
        6,
        4,
        6,
        7,
        0,
        2,
        1,
        0,
        3,
        2,
        0,
        1,
        5,
        0,
        5,
        4,
        1,
        2,
        6,
        1,
        6,
        5,
        2,
        3,
        7,
        2,
        7,
        6,
        3,
        0,
        4,
        3,
        4,
        7,
    ]
    ET.SubElement(
        asset,
        "mesh",
        name=name,
        vertex=scene.fmt(pts),
        face=" ".join(map(str, faces)),
        texcoord=scene.fmt(uv),
    )
    ET.SubElement(
        parent,
        "geom",
        name=name + "_surface",
        type="mesh",
        mesh=name,
        pos=scene.fmt(center),
        material=mat,
        contype="0",
        conaffinity="0",
        mass="0",
    )


def square_board(turn):
    px = 80
    im = Image.new("RGB", (800, 900), "#ead8a8")
    draw = ImageDraw.Draw(im)

    def proj(f, r):
        return (80 + f * px, 810 - r * px)

    for n in range(10):
        draw.line([proj(0, n), proj(8, n)], fill="#52432e", width=3)
    for f in range(9):
        if f in (0, 8):
            draw.line([proj(f, 0), proj(f, 9)], fill="#52432e", width=3)
        else:
            draw.line([proj(f, 0), proj(f, 4)], fill="#52432e", width=3)
            draw.line([proj(f, 5), proj(f, 9)], fill="#52432e", width=3)
    for r in (0, 7):
        draw.line([proj(3, r), proj(5, r + 2)], fill="#52432e", width=3)
        draw.line([proj(5, r), proj(3, r + 2)], fill="#52432e", width=3)
    font = ImageFont.truetype(ASCII, 36)
    for f in range(9):
        for y in (46, 858):
            draw.text((proj(f, 0)[0], y), FILES[f], fill="#352c21", font=font, anchor="mm")
    for r in range(10):
        for x in (30, 766):
            draw.text((x, proj(0, r)[1]), str(r), fill="#352c21", font=font, anchor="mm")
    font = ImageFont.truetype(FONT, 43, index=2)
    draw.text(
        (400, 450),
        "红走" if turn == "red" else "黑走",
        font=font,
        anchor="mm",
        fill="#a81d20" if turn == "red" else "#222",
    )
    return im


def layout(seed):
    rng = np.random.default_rng(np.random.SeedSequence([seed, 3304]))
    hand = "right" if seed % 2 == 0 else "left"
    # The active hand follows the visible bench dock. Turn and arrangement vary independently.
    turn = "red" if seed % 4 in (1, 2) else "black"
    flip = seed % 3 == 0
    rookfile = FILES[int(rng.choice([0, 2, 6, 8]))]
    near = int(rng.choice([3, 4]))
    far = int(rng.choice([5, 6]))
    pieces = {"f0" if flip else "d0": "K", "d9" if flip else "f9": "k"}
    if turn == "red":
        pieces.update({rookfile + str(near): "R", rookfile + str(far): "p"})
    else:
        pieces.update({rookfile + str(near): "P", rookfile + str(far): "r"})
    return hand, turn, pieces, rng


def fixture(seed):
    hand, turn, truth, rng = layout(seed)
    tree = ET.parse(scene.OFFICIAL / "g1d-dex1-preview.xml").getroot()
    tree.find("compiler").set(
        "meshdir", str(scene.OFFICIAL / "unitree_ros/robots/g1_d_description")
    )
    ET.SubElement(
        tree,
        "option",
        timestep=str(scene.DT),
        integrator="implicitfast",
        iterations="60",
        cone="elliptic",
    )
    world = tree.find("worldbody")
    asset = tree.find("asset")
    act = ET.SubElement(tree, "actuator")
    for geom in world.iter("geom"):
        geom.attrib.update(contype="0", conaffinity="0")
    for body in world.iter("body"):
        for j in list(body.findall("joint")):
            name = j.get("name")
            arm = any(name == s + "_" + a + "_joint" for a in scene.ARM for s in HANDS)
            finger = "_dex1_finger_joint_" in name
            if arm or finger:
                body.set("gravcomp", "1")
                j.set("armature", ".08" if arm else ".025")
                j.set("damping", "5" if arm else "1")
                ET.SubElement(
                    act,
                    "position",
                    name=name,
                    joint=name,
                    kp="1450" if arm else "1700",
                    kv="18" if arm else "10",
                )
            else:
                if name in ("LZ_mt_Joint", "LZ_it_Joint"):
                    pos = np.fromstring(body.get("pos"), sep=" ")
                    pos[2] += 0.050
                    body.set("pos", scene.fmt(pos))
                body.remove(j)
    for side in HANDS:
        wrist = world.find(f".//body[@name='{side}_wrist_yaw_link']")
        ET.SubElement(
            wrist, "site", name=side + "_grip", pos=".1588 0 0", rgba="0 0 0 0", size=".001"
        )
        for i, sgn in ((1, -1), (2, 1)):
            finger = world.find(f".//body[@name='{side}_dex1_finger_link_{i}']")
            ET.SubElement(
                finger,
                "geom",
                type="box",
                name=f"{side}_pad_{i}",
                pos=scene.fmt([0.054, sgn * 0.028, sgn * 0.010658]),
                size=".007 .0025 .005",
                friction="2 .008 .0001",
                condim="4",
                solref=".008 1",
                solimp=".95 .99 .001",
                mass=".001",
                rgba=".18 .19 .2 1",
            )
        ET.SubElement(
            wrist,
            "camera",
            name=side + "_wrist",
            pos=".080 0 .105",
            xyaxes="0 -1 0 .90 0 .435",
            fovy="70",
        )
    ET.SubElement(
        world,
        "geom",
        name="table",
        type="box",
        size=".45 .60 .015",
        pos=scene.fmt([0.57, 0, TABLE - 0.015]),
        rgba=".29 .34 .35 1",
    )
    scene.add_official_bench(tree, world, "box")
    assets = {}
    center = np.r_[0.365, HANDS[hand] * 0.155, TABLE + 0.001]
    # Board texture dimensions and margins correspond exactly to the calibrated 24 mm square spacing.
    material(asset, "print", square_board(turn), assets)
    ET.SubElement(
        world,
        "geom",
        name="board",
        type="box",
        pos=scene.fmt(center),
        size=".135 .120 .001",
        rgba=".69 .58 .42 1",
    )
    plate(asset, world, "board_print", "print", center + [0, 0, 0.00113], 0.240, 0.270)
    dc = coord("discard", hand)
    ET.SubElement(
        world,
        "geom",
        name="discard",
        type="cylinder",
        size=".029 .001",
        pos=scene.fmt([*dc, TABLE + 0.001]),
        rgba=".18 .63 .59 1",
    )
    for sq, code in truth.items():
        xy = coord(sq, hand) + rng.uniform(-0.0008, 0.0008, 2)
        body = ET.SubElement(
            world,
            "body",
            name="piece_" + code,
            pos=scene.fmt([*xy, TABLE + 0.002 + PIECE_HEIGHT / 2 + 0.0005]),
        )
        ET.SubElement(body, "freejoint", name="free_" + code)
        ET.SubElement(
            body,
            "geom",
            name="stone_" + code,
            type="cylinder",
            size=scene.fmt([RADIUS, PIECE_HEIGHT / 2]),
            mass=".065",
            friction="1.7 .008 .0001",
            condim="4",
            rgba=".89 .79 .56 1",
        )
        im = Image.new("RGB", (160, 160), "#eedbb2")
        d = ImageDraw.Draw(im)
        d.text(
            (80, 78),
            CODES[code],
            font=ImageFont.truetype(FONT, 147, index=2),
            anchor="mm",
            fill="#ab1015" if code.isupper() else "#16181c",
        )
        key = "label_" + ("red_" if code.isupper() else "black_") + code.lower()
        material(asset, key, im, assets)
        plate(asset, body, "glyph_" + code, key, [0, 0, PIECE_HEIGHT / 2 + 0.00008], 0.0155, 0.0155)
    ET.SubElement(
        world, "light", pos=".40 -.10 1.4", dir="0 0 -1", diffuse=".55 .55 .55", castshadow="false"
    )
    return (
        mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode"), assets=assets),
        hand,
        turn,
        truth,
    )


class Servo:
    def __init__(self, m, d, hand):
        self.m, self.d, self.hand = m, d, hand
        self.ref = mj.MjData(m)
        names = [hand + "_" + a + "_joint" for a in scene.ARM]
        self.q = [m.joint(n).qposadr[0] for n in names]
        self.v = [m.joint(n).dofadr[0] for n in names]
        self.j = [m.joint(n).id for n in names]
        self.a = [m.actuator(n).id for n in names]
        fingers = [f"{hand}_dex1_finger_joint_{i}" for i in (1, 2)]
        self.f = [m.actuator(n).id for n in fingers]
        self.fq = [m.joint(n).qposadr[0] for n in fingers]
        self.site = m.site(hand + "_grip").id
        self.rotation = Rotation.from_euler("y", 48, degrees=True).as_matrix()
        self.park = np.array([0.26, HANDS[hand] * 0.315, TABLE + 0.125])
        self.goal = self.park.copy()
        self.aperture = 0.023
        self.ref.qpos[self.q] = np.array([0.23, -0.94, -0.12, -0.51, 1.3, 0.91, -0.46]) * (
            [1, -1, -1, 1, -1, 1, -1] if hand == "left" else 1
        )
        q = self.solve(self.goal)
        d.qpos[self.q] = q
        d.ctrl[self.a] = q
        d.qpos[self.fq] = self.aperture
        d.ctrl[self.f] = self.aperture

    def solve(self, p):
        from scipy.optimize import least_squares

        m, d = self.m, self.ref
        limits = m.jnt_range[self.j].T
        previous = np.clip(d.qpos[self.q], *limits)

        def residual(q):
            d.qpos[self.q] = q
            mj.mj_fwdPosition(m, d)
            return np.r_[
                d.site_xpos[self.site] - p,
                0.065
                * Rotation.from_matrix(
                    d.site_xmat[self.site].reshape(3, 3) @ self.rotation.T
                ).as_rotvec(),
                0.0025 * (q - previous),
            ]

        result = least_squares(residual, previous, bounds=limits, max_nfev=55, ftol=1e-8, gtol=1e-8)
        d.qpos[self.q] = result.x
        mj.mj_fwdPosition(m, d)
        return result.x.copy()

    def prep(self, p, aperture):
        self.ref.qpos[self.q] = self.d.qpos[self.q]
        keys = [self.d.ctrl[self.a].copy()]
        for f in np.linspace(0.1, 1, 10):
            keys.append(self.solve(self.goal + (p - self.goal) * f))
        old = self.aperture
        self.goal = p.copy()
        self.aperture = aperture
        return np.array(keys), old

    def drive(self, keys, old, f):
        s = f * f * (3 - 2 * f)
        k = min(9, int(s * 10))
        self.d.ctrl[self.a] = keys[k] + (keys[k + 1] - keys[k]) * (s * 10 - k)
        self.d.ctrl[self.f] = old + (self.aperture - old) * s

    def public(self):
        return {
            "joint_rad": self.d.qpos[self.q].round(3).tolist(),
            "finger_slide_mm": (self.d.qpos[self.fq] * 1000).round(2).tolist(),
        }


def normalized_board(board):
    if not isinstance(board, dict) or not all(
        isinstance(k, str) and re.fullmatch("[a-i][0-9]", k) and isinstance(v, str) and v in CODES
        for k, v in board.items()
    ):
        raise ValueError("board must map occupied squares to K,k,R,r,P,p")
    return dict(board)


def legal_moves(board, turn):
    import pyffish

    rows = []
    for rank in reversed(range(10)):
        row = ""
        empty = 0
        for file in FILES:
            piece = board.get(file + str(rank))
            if piece:
                row += (str(empty) if empty else "") + piece
                empty = 0
            else:
                empty += 1
        rows.append(row + (str(empty) if empty else ""))
    fen = "/".join(rows) + (" w" if turn == "red" else " b") + " - - 0 1"
    moves = pyffish.legal_moves("xiangqi", fen, [])

    def square(file, rank):
        return file + str(int(rank) - 1)

    converted = []
    for mv in moves:
        m = re.fullmatch(r"([a-i])(10|[1-9])([a-i])(10|[1-9])", mv)
        if m:
            converted.append((square(*m.group(1, 2)), square(*m.group(3, 4))))
    return fen, converted


class Scorer:
    def __init__(self, m, d, hand, turn, truth, version):
        self.m, self.d, self.hand, self.turn, self.truth, self.version = (
            m,
            d,
            hand,
            turn,
            truth,
            version,
        )
        self.bodies = {code: m.body("piece_" + code).id for code in truth.values()}
        self.geoms = {code: m.geom("stone_" + code).id for code in truth.values()}
        self.stone_ids = {v: k for k, v in self.geoms.items()}
        self.pads = {m.geom(f"{s}_pad_{i}").id: (s, i) for s in HANDS for i in (1, 2)}
        self.support = {m.geom(n).id: n for n in ("board", "discard", "table")}
        self.lifted = []
        self.stable = 0.0
        self.rows = []
        self.elapsed = 0.0

    def sample(self, op, tick):
        d, m = self.d, self.m
        contacts = {k: set() for k in self.geoms}
        supports = {}
        for i, c in enumerate(d.contact):
            if c.geom1 in self.stone_ids:
                a, b = c.geom1, c.geom2
            elif c.geom2 in self.stone_ids:
                a, b = c.geom2, c.geom1
            else:
                continue
            f = np.zeros(6)
            mj.mj_contactForce(m, d, i, f)
            if f[0] <= 1e-5:
                continue
            code = self.stone_ids[a]
            if b in self.pads:
                contacts[code].add(self.pads[b])
            if b in self.support:
                supports[code] = self.support[b]
        for code, body in self.bodies.items():
            if d.xpos[body, 2] < TABLE + 0.038:
                continue
            for side in HANDS:
                if {(side, 1), (side, 2)} <= contacts[code] and (code, side) not in self.lifted:
                    self.lifted.append((code, side))
        settled = len(supports) == len(self.bodies) and not any(contacts.values())
        for code in self.bodies:
            v = m.joint("free_" + code).dofadr[0]
            settled = (
                settled
                and np.linalg.norm(d.qvel[v : v + 3]) < 0.003
                and np.linalg.norm(d.qvel[v + 3 : v + 6]) < 0.05
            )
        self.stable = self.stable + scene.DT if settled else 0.0
        self.supports = supports
        if tick:
            self.rows.append(
                dict(
                    t=round(d.time, 3),
                    op=op,
                    xyz={k: d.xpos[v].round(6).tolist() for k, v in self.bodies.items()},
                    supports=dict(supports),
                    pad_contacts={k: sorted(v) for k, v in contacts.items() if v},
                )
            )

    def score(self, declaration, final, parked):
        board = declaration.get("board", {})
        src = declaration.get("from")
        dst = declaration.get("to")
        fen, legal = legal_moves(self.truth, self.turn)
        kind = (dst in self.truth) == (self.version == "v3.4")
        rule = (src, dst) in legal and kind
        initial_read = (
            board == self.truth
            and declaration.get("turn") == self.turn
            and declaration.get("orientation") == "red_near"
        )
        expected = dict(self.truth)
        if rule:
            expected[dst] = expected.pop(src)
        actual = {}
        errors = {}
        discards = []
        for code, body in self.bodies.items():
            xy = self.d.xpos[body, :2]
            square = min(
                (f + str(r) for f in FILES for r in range(10)),
                key=lambda s: np.linalg.norm(coord(s, self.hand) - xy),
            )
            error = float(np.linalg.norm(coord(square, self.hand) - xy))
            if error <= STEP * 0.25 and self.supports.get(code) == "board":
                actual[square] = code
                errors[code] = error
            elif (
                np.linalg.norm(coord("discard", self.hand) - xy) + RADIUS <= 0.029
                and self.supports.get(code) == "discard"
            ):
                discards.append(code)
        expected_lifts = ([self.truth[dst]] if self.version == "v3.4" and rule else []) + (
            [self.truth[src]] if rule else []
        )
        ordered = [code for code, side in self.lifted]
        discard_ok = discards == ([self.truth[dst]] if self.version == "v3.4" and rule else [])
        return dict(
            success=bool(
                initial_read
                and rule
                and actual == expected
                and final == actual
                and ordered == expected_lifts
                and discard_ok
                and parked
                and self.stable >= 1
            ),
            initial_read_correct=initial_read,
            legal_move=rule,
            expected_final_board=expected,
            measured_final_board=actual,
            final_read_correct=final == actual,
            initial_fen=fen,
            selected_move=[src, dst],
            captured_disk_in_discard=discard_ok if self.version == "v3.4" else None,
            bilateral_lift_order=self.lifted,
            expected_lift_order=expected_lifts,
            center_errors_mm={k: 1000 * v for k, v in errors.items()},
            final_target_error_squares=(
                errors.get(self.truth.get(src), 1.0) / STEP if rule else None
            ),
            both_arms_parked=parked,
            stable_s=round(self.stable, 3),
            control_period_s=scene.DT,
            cell_pitch_mm=STEP * 1000,
            adaptations="9x10 printed bench jig, 24 mm spacing; 20 mm diameter x 20 mm high free disks (.065 kg), compact 14x5x10 mm jaw pads. Fixed G1-D base, both arms actuated. Sparse four-piece legal endgames. Static two overhead RGB cameras and two wrist RGB cameras. No hardware.",
            rule_engine="pyffish.legal_moves(xiangqi) post-run only",
            physics_truth_trace=self.rows,
        )


class Episode:
    fps = 10

    def __init__(self, version, seed):
        self.version = version
        self.m, hand, turn, truth = fixture(seed)
        self.d = mj.MjData(self.m)
        self.arms = {h: Servo(self.m, self.d, h) for h in HANDS}
        self._judge = Scorer(self.m, self.d, hand, turn, truth, version)
        self.renderer = mj.Renderer(self.m, width=W, height=H)
        self.camera = mj.MjvCamera()
        self.camera.distance = 0.6
        self.camera.elevation = -90
        self.camera.orthographic = 1
        self.declaration = {}
        self.final = {}
        self.action = "reset"
        self.finished = False
        self.frames = []
        self._active = None
        self._tick = 0
        self.next_capture = 0
        self.instructions = (
            "Read the active printed Chinese chess board from the two overhead RGB panels. LEFT DOCK is the LEFT hand; RIGHT DOCK is the RIGHT hand. "
            "The other bench dock is empty. Lower panels are live wrist RGB. In both overhead views files a..i run left to right, ranks 9..0 run top to bottom; red is near rank 0. "
            "The river says 红走 (red to play) or 黑走 (black to play). Red glyphs 帅,车,兵 encode K,R,P; black 将,車,卒 encode k,r,p. "
            "First submit ALL occupied intersections, turn, orientation, and one self-selected legal move: "
            '{"op":"declare","board":{"a2":"R",...},"turn":"red","orientation":"red_near","from":"a2","to":"a3","hand":"left"}. '
            "Use the true image, not the example. "
            + "Choose a legal "
            + (
                "capture; remove the opposing target disk to discard first. "
                if version == "v3.4"
                else "noncapture to an empty square. "
            )
            + 'Next {"op":"pick","cell":"a2","hand":"left"} uses calibrated board marks to pinch and lift; observe. '
            'Then {"op":"align","cell":"a3","hand":"left"} or cell "discard" to align over the turquoise waste tray; inspect the camera before {"op":"release","hand":"left"}. '
            "Release lowers to the support, opens, parks and waits. Repeat pick/align/release for the moving disk after a capture. "
            'Finally reread the actual whole board in the camera and submit {"op":"finish","board":{...}}. Always send one op per turn. '
            "No automatic square selection or object tracking. Use a new camera image after every pick, alignment and release."
        )
        mj.mj_forward(self.m, self.d)
        for _ in range(150):
            mj.mj_step(self.m, self.d)
        mj.mj_forward(self.m, self.d)
        self._judge.sample("reset", True)

    def _image(self):
        result = Image.new("RGB", (W * 2, H + 160), (21, 28, 33))
        for k, hand in enumerate(HANDS):
            self.renderer.update_scene(self.d, camera=self.camera)
            for c in self.renderer.scene.camera:
                c.pos[:] = [0.365, HANDS[hand] * 0.155, 1.55]
                c.forward[:] = [0, 0, -1]
                c.up[:] = [1, 0, 0]
                c.orthographic = 1
                c.frustum_top = 0.155
                c.frustum_bottom = -0.155
                c.frustum_center = 0
                c.frustum_width = 0
            result.paste(Image.fromarray(self.renderer.render()), (W * k, 0))
            self.renderer.update_scene(self.d, camera=hand + "_wrist")
            image = Image.fromarray(self.renderer.render()).resize((160, 160))
            result.paste(image, (W * k + 110, H))
        draw = ImageDraw.Draw(result)
        for k, hand in enumerate(HANDS):
            draw.text(
                (W * k + 5, 3),
                hand.upper() + " DOCK / TOP",
                fill="white",
                stroke_width=1,
                stroke_fill="#203040",
            )
            draw.text((W * k + 5, H + 8), hand.upper() + " WRIST", fill="white")
        return result

    def observe(self):
        return self._image(), {
            "simulation_s": round(self.d.time, 3),
            "left": self.arms["left"].public(),
            "right": self.arms["right"].public(),
        }

    def _move(self, arm, p, aperture, duration):
        p = np.array(p)
        keys, old = arm.prep(p, aperture)
        ticks = max(1, math.ceil(duration / scene.DT))
        for i in range(ticks):
            arm.drive(keys, old, (i + 1) / ticks)
            mj.mj_step(self.m, self.d)
            self._tick += 1
            capture = self._tick % 50 == 0
            self._judge.sample(self.action, capture)
            if capture:
                self.frames.append(self._image())

    def act(self, a):
        if self.finished:
            raise ValueError("episode already finished")
        op = a.get("op")
        self.frames = []
        self.action = str(op)
        if op == "declare":
            if self.declaration:
                raise ValueError("declaration already recorded")
            board = normalized_board(a.get("board"))
            if a.get("hand") not in HANDS:
                raise ValueError("declare hand as left or right")
            self.declaration = {**a, "board": board}
            return [self._image()]
        if op == "finish":
            self.final = normalized_board(a.get("board", {}))
            self.finished = True
            return [self._image()]
        if not self.declaration:
            raise ValueError("declare board and move before acting")
        hand = a.get("hand", self.declaration["hand"])
        if hand not in HANDS:
            raise ValueError("unknown hand")
        arm = self.arms[hand]
        if op == "pick":
            if self._active is not None:
                raise ValueError("release current grip before a new pickup")
            xy = coord(a.get("cell"), hand)
            self._move(arm, [*xy, TABLE + 0.062], 0.023, 1.2)
            self._move(arm, [*xy, TABLE + 0.015], 0.023, 0.7)
            self._move(arm, arm.goal, 0.0, 0.4)
            self._move(arm, [*xy, TABLE + 0.062], 0.0, 0.65)
            self._active = hand
        elif op == "align":
            if self._active != hand:
                raise ValueError("pick with this hand first")
            xy = coord(a.get("cell"), hand)
            self._move(arm, [*xy, TABLE + 0.062], 0.0, 1.05)
        elif op == "release":
            if self._active != hand:
                raise ValueError("no grip in this hand")
            self._move(arm, [*arm.goal[:2], TABLE + 0.015], 0.0, 0.70)
            self._move(arm, arm.goal, 0.023, 0.45)
            self._move(arm, [*arm.goal[:2], TABLE + 0.062], 0.023, 0.55)
            self._move(arm, arm.park, 0.023, 0.75)
            self._move(arm, arm.park, 0.023, 1.15)
            self._active = None
        else:
            raise ValueError("unknown op")
        return self.frames

    def score(self):
        parked = True
        for arm in self.arms.values():
            if (
                np.linalg.norm(self.d.site_xpos[arm.site] - arm.park) > 0.012
                or np.min(self.d.qpos[arm.fq]) < 0.018
            ):
                parked = False
        return dict(
            version=self.version,
            policy_finished=self.finished,
            **self._judge.score(self.declaration, self.final, parked),
        )

    def close(self):
        self.renderer.close()


def begin(version, seed):
    if version not in ("v3.3", "v3.4"):
        raise ValueError("unknown Xiangqi version")
    return Episode(version, seed)
