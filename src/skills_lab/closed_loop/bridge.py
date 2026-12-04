"""Two-pigment G1-D contact drawing, with a frozen, post-episode photo rubric."""

import hashlib
import json
import math
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree

import writing as pen

mj = pen.mj
HERE = Path(__file__).resolve().parent
from paths import ROOT, SKILLS_ROOT
RUBRIC = ROOT / "demo/closed-loop/bridge-assets/rubric.json"
PHOTO = SKILLS_ROOT / "skills/g1d_draw/assets/golden_gate_bridge/reference_gold_bridge.jpg"
COLORS = {"vermilion": [0.86, 0.19, 0.035, 1], "blue": [0.025, 0.16, 0.78, 1]}
WELLS = {"vermilion": (-0.034, -0.011), "blue": (0.034, -0.011), "water": (0.034, 0.011)}


def make_reference(path):
    # Only the original photograph and coordinate rulers are shown to the decision model.
    width, height = 720, 480
    canvas = Image.new("RGB", (width, height), "#eee9df")
    with Image.open(PHOTO) as photo:
        span = (round(width * 0.88), round(height * 0.86))
        canvas.paste(
            photo.convert("RGB").resize(span, Image.Resampling.LANCZOS),
            (round(width * 0.06), round(height * 0.07)),
        )
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
    for k in range(0, 1001, 100):
        x, y = k * (width - 1) / 1000, k * (height - 1) / 1000
        draw.line((x, 0, x, 10), fill="black")
        draw.text((min(max(1, x - 9), width - 30), 12), str(k), font=font, fill="#233547")
        draw.line((0, y, 8, y), fill="black")
        draw.text((9, min(max(26, y - 7), height - 18)), str(k), font=font, fill="#233547")
    canvas.save(path)


def annotations():
    rubric = json.loads(RUBRIC.read_text())
    for item in rubric["annotations"]:
        uv = np.array([60, 70]) + np.array(item["points"]) / [645, 430] * [880, 860]
        item["mm"] = uv * [0.060, 0.040]
    return rubric


def sample(polyline):
    points = np.asarray(polyline)
    if len(points) < 2:
        return points
    lengths = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    n = max(2, math.ceil(lengths[-1] / 0.05) + 1)
    return np.column_stack(
        [np.interp(np.linspace(0, lengths[-1], n), lengths, points[:, i]) for i in range(2)]
    )


def annotation_image(path, ink=()):
    # The model never receives this annotated image; it is a human scoring reference.
    canvas = Image.new("RGB", (900, 600), "#faf7ef")
    with Image.open(PHOTO) as p:
        im = p.convert("RGB").resize((792, 516), Image.Resampling.LANCZOS)
        im = Image.blend(im, Image.new("RGB", im.size, "white"), 0.72)
        canvas.paste(im, (54, 42))
    draw = ImageDraw.Draw(canvas)
    for a in annotations()["annotations"]:
        q = [tuple(x * 15) for x in a["mm"]]
        paint = "#f1bf9b" if a["color"] == "vermilion" else "#b6d1f0"
        draw.line(q, fill=paint, width=60, joint="curve")
        draw.line(
            q, fill="#77472c" if a["color"] == "vermilion" else "#476a8b", width=2, joint="curve"
        )
    for color, pts in ink:
        if len(pts) > 1:
            draw.line(
                [tuple(x * 15) for x in pts],
                fill="#c93308" if color == "vermilion" else "#0745bf",
                width=6,
                joint="curve",
            )
    canvas.save(path)


class Bridge(pen.WritingEpisode):
    fps = 8
    instructions = (
        "Paint a two-color line study of the supplied Golden Gate Bridge photo. The reference image is the WHOLE paper including its margins and the public normalized 0..1000 rulers, x right, y down. "
        'First measure the blank paper with {"type":"measure"}. Use {"type":"dip","color":"vermilion"} or blue to load real simulated paint; switching colors automatically contacts rinse water first. '
        "Use vermilion for the two distinct long vertical uprights of the dominant near tower and the single visible diagonal roadway from its left visible edge to its far right endpoint. "
        "Use blue for the two outer sky-facing main suspension cable silhouettes: from the left photo edge up to the near tower, and from the near tower down through the sag and back up to the top of the distant tower. "
        "Trace the photographed perspective and choose vertices yourself using the ruler. Ignore vertical hangers, tower cross-bars, far tower legs and scenery. "
        'Submit each separate continuous line as {"type":"stroke","points":[[u,v],...]}; the arm lowers the loaded pen, follows the points, lifts and parks. '
        'Reinspect the current paper after each action. Submit {"type":"finish"} once measured, both colors used and the structures complete.'
    )

    def __init__(self, seed):
        super().__init__("v2.2", seed)
        self.renderer.close()
        with tempfile.TemporaryDirectory() as temp:
            xml = Path(temp) / "scene.xml"
            mj.mj_saveLastXML(str(xml), self.model)
            tree = ET.parse(xml).getroot()
        world = tree.find("worldbody")
        for color, offset in WELLS.items():
            xy = pen.CAM_XY + offset
            rgba = COLORS.get(color, [0.25, 0.85, 0.74, 1])
            ET.SubElement(
                world,
                "geom",
                name="well_" + color,
                type="cylinder",
                size=".0026 .0008",
                pos=" ".join(map(str, [*xy, pen.NOMINAL_Z - 0.0008])),
                rgba=" ".join(map(str, rgba)),
                condim="1",
                solref=".006 1",
            )
        self.model = mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode"))
        self.data = mj.MjData(self.model)
        self.ref = mj.MjData(self.model)
        self.nib = self.model.geom("nib").id
        self.sheet = self.model.geom("paper").id
        self.tool_site = self.model.site("tool_touch_site").id
        self.touch_adr = self.model.sensor("pen_normal_force").adr[0]
        self.renderer = mj.Renderer(self.model, height=pen.H, width=pen.W, max_geom=6000)
        self.data.qpos[:] = self._ik(self.park)
        self.data.ctrl[:] = self.data.qpos
        mj.mj_forward(self.model, self.data)
        self.pigment = None
        self.ink_colors = []
        self.events = []
        self.probes = []
        self.transfer_ink = 0
        self.peak_well = {k: 0.0 for k in WELLS}

    def _deposit_ink(self):
        # The touch sensor is public; geom identities and actual paper/ink contacts are private.
        for i, c in enumerate(self.data.contact):
            if self.nib not in (c.geom1, c.geom2) or c.efc_address < 0:
                continue
            other = c.geom1 if c.geom2 == self.nib else c.geom2
            name = self.model.geom(other).name
            if name.startswith("well_"):
                f = np.zeros(6)
                mj.mj_contactForce(self.model, self.data, i, f)
                k = name[5:]
                self.peak_well[k] = max(self.peak_well[k], float(f[0]))
        if not self.pigment:
            self._ink_contact = False
            return
        before = len(self.traces)
        super()._deposit_ink()
        if len(self.traces) > before:
            self.ink_colors.append(self.pigment)
        if self.phase == "transfer" and self._ink_contact:
            self.transfer_ink += 1

    def _image(self, overview=False):
        camera = "overhead"
        if overview:
            camera = mj.MjvCamera()
            camera.lookat[:] = [0.17, -0.08, 0.83]
            camera.distance, camera.azimuth, camera.elevation = 1.0, 42, -22
        self.renderer.update_scene(self.data, camera=camera)
        scene = self.renderer.scene
        for color, points in zip(self.ink_colors, self.render_traces, strict=True):
            for a, b in zip(points, points[1:]):
                g = scene.geoms[scene.ngeom]
                mj.mjv_initGeom(
                    g,
                    mj.mjtGeom.mjGEOM_CAPSULE,
                    np.zeros(3),
                    np.zeros(3),
                    np.eye(3).ravel(),
                    np.array(COLORS[color]),
                )
                mj.mjv_connector(g, mj.mjtGeom.mjGEOM_CAPSULE, pen.NIB, a, b)
                scene.ngeom += 1
        return Image.fromarray(self.renderer.render())

    def observe(self):
        im, state = super().observe()
        state.update(pigment=self.pigment or "dry", paper_measured=len(self.probes) == 4)
        return im, state

    def touch_at(self, xy, phase):
        high = pen.NOMINAL_Z + 0.010
        self.phase = "transfer"
        self._move(np.r_[xy, high], 0.32)
        self.phase = phase
        self._move(np.r_[xy, pen.NOMINAL_Z + 0.0015], 0.16)
        while not self.on and self.target[2] > pen.NOMINAL_Z - 0.0012:
            self._move(self.target - [0, 0, 0.0001], 0.028)
        if not self.on:
            raise RuntimeError("Tactile descent missed " + phase)
        self._move(self.target - [0, 0, 0.00018], 0.06)
        record = dict(
            phase=phase,
            measured_tip_xyz_m=self.data.site_xpos[self.tool_site].tolist(),
            force_N=self.force,
        )
        self.phase = "withdraw"
        self._move(np.r_[xy, high], 0.20)
        return record

    def act(self, action):
        kind = action.get("type", action.get("op"))
        if self.end:
            raise ValueError("Episode finished")
        if kind == "finish":
            return super().act({"type": "finish"})
        self._frames = []
        if kind == "measure":
            if self.pigment:
                raise ValueError("Measure the sheet with a dry pen first")
            self.probes = []
            for xy in self._calibrated_xy(
                np.array([[130, 130], [870, 130], [130, 870], [870, 870]])
            ):
                self.probes.append(self.touch_at(xy, "measure"))
        elif kind == "dip":
            color = action.get("color")
            if color not in COLORS:
                raise ValueError("Select vermilion or blue")
            if len(self.probes) != 4:
                raise ValueError("Measure the paper first")
            for k in ["water", color] if self.pigment and self.pigment != color else [color]:
                self.peak_well[k] = 0
                event = self.touch_at(pen.CAM_XY + WELLS[k], "dip_" + k)
                if self.peak_well[k] <= 0:
                    raise RuntimeError("Expected pigment-well contact")
                self.pigment = None if k == "water" else k
                self.events.append(dict(**event, pad=k, peak_normal_force_N=self.peak_well[k]))
        elif kind == "stroke":
            if not self.pigment:
                raise ValueError("Measure and load pigment before drawing")
            return super().act(action)
        else:
            raise ValueError("Use measure, dip, stroke or finish")
        self.phase = "transfer"
        self._move(self.park, 0.32)
        return self._frames

    def measured(self):
        center = self.data.geom_xpos[self.sheet, :2]
        return [
            (color, (np.asarray(trace)[:, :2] - center) * [1000, -1000] + [30, 20])
            for color, trace in zip(self.ink_colors, self.traces, strict=True)
        ]

    def score(self):
        # Invoked after the runner stops, including on a decision-budget exhaustion.
        rubric = annotations()
        measured = self.measured()

        def tree(chunks):
            return cKDTree(np.vstack(chunks)) if chunks else None

        def lengths(chunks, target):
            if not chunks:
                return 0, 0
            pts = np.vstack(chunks)
            return (
                int(np.count_nonzero(target.query(pts)[0] <= 2)) if target is not None else 0
            ), len(pts)

        hits = {s: [0, 0] for s in ("tower", "deck", "cables")}
        precision = {}
        for col in COLORS:
            ink = [sample(q) for c, q in measured if c == col]
            ref = [a for a in rubric["annotations"] if a["color"] == col]
            expected = [sample(a["mm"]) for a in ref]
            h, n = lengths(ink, tree(expected))
            precision[col] = h / n if n else 0
            observed = tree(ink)
            for a, q in zip(ref, expected, strict=True):
                h, n = lengths([q], observed)
                v = hits[a["structure"]]
                v[0] += h
                v[1] += n
        coverage = {k: h / n for k, (h, n) in hits.items()}
        pooled = sum(x[0] for x in hits.values()) / sum(x[1] for x in hits.values())
        pads = {e["pad"] for e in self.events}
        parked = bool(
            not self.on and np.linalg.norm(self.data.site_xpos[self.tool_site] - self.park) < 0.002
        )
        ok = (
            self.end
            and pooled >= 0.85
            and min(coverage.values()) >= 0.85
            and min(precision.values()) >= 0.85
            and self.transfer_ink == 0
            and parked
            and len(self.probes) == 4
            and pads == set(WELLS)
        )
        return dict(
            passed=bool(ok),
            policy_finished=self.end,
            geometry_coverage=coverage,
            pooled_mainline_coverage=pooled,
            pigment_precision=precision,
            lateral_transfer_ink_samples=self.transfer_ink,
            physical_probe_measurements=self.probes,
            physical_palette_contacts=self.events,
            all_parked_without_contact=parked,
            ink_strokes_by_color=self.ink_colors,
            rubric_sha256=hashlib.sha256(RUBRIC.read_bytes()).hexdigest(),
            photo_sha256=hashlib.sha256(PHOTO.read_bytes()).hexdigest(),
        )

    def save_evidence(self, path):
        import gzip, csv

        with gzip.open(path, "wt", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(
                [
                    "sim_time_s",
                    "stroke_count",
                    "phase",
                    "tip_bottom_above_paper_m",
                    "normal_force_N",
                    "pen_contact",
                ]
            )
            writer.writerows(self.series)
        annotation_image(Path(path).parent / "annotation-ink-overlay.png", self.measured())
        ink = [dict(color=c, points_mm=sample(q).round(3).tolist()) for c, q in self.measured()]
        (Path(path).parent / "contact-ink.json").write_text(json.dumps(ink) + "\n")


def begin(version, seed):
    if version != "v3.5":
        raise ValueError(version)
    return Bridge(seed)
