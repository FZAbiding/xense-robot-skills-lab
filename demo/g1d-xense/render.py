"""Run from the repository root with .venv/bin/python demo/g1d-xense/render.py."""
import json
import hashlib
import os
import subprocess
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw

out = Path(__file__).resolve().parent
root = out.parents[1]
xml = root / "artifacts/unitree-official/g1d-dex1-preview.xml"
plan_path = out / "plan.json"
batches = [b for b in json.loads(plan_path.read_text())["batches"] if b["phase"] == "PAINT"]
points, spans = [], []
for batch in batches:
    start = len(points)
    points.extend([[p[k] for k in "xyz"] for p in batch["action"]])
    spans.extend([(start + s["start"], start + s["end"]) for s in batch["strokes"]])
assert len(spans) == 8
points = np.array(points)
offset = np.array([.29, -.205, .63])
tree = ET.parse(xml)
tree.find("compiler").set("meshdir", str(xml.parent / "unitree_ros/robots/g1_d_description"))
world = tree.find("worldbody")
wrist = world.find(".//body[@name='right_wrist_yaw_link']")
ET.SubElement(wrist, "site", name="pen_tip", pos=".115 0 -.08", size=".002", rgba=".1 .6 1 1")
ET.SubElement(wrist, "geom", type="capsule", fromto=".115 0 .025 .115 0 -.08",
              size=".003", rgba=".1 .6 1 1", contype="0", conaffinity="0")
ET.SubElement(world, "geom", type="box", pos=".32 -.185 .6475", size=".03 .02 .002",
              euler="-.01 -.02 0", rgba=".96 .96 .9 1")
ET.SubElement(world, "light", pos="1 -1 2", dir="-.5 .4 -1", diffuse=".8 .8 .8")
model = mj.MjModel.from_xml_string(ET.tostring(tree.getroot(), encoding="unicode"))
data = mj.MjData(model)
names = ["shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow", "wrist_roll", "wrist_pitch", "wrist_yaw"]
joints = [model.joint("right_" + name + "_joint") for name in names]
q = [int(j.qposadr[0]) for j in joints]
v = [int(j.dofadr[0]) for j in joints]
limits = np.array([j.range for j in joints])
tip = model.site("pen_tip").id
renderer = mj.Renderer(model, height=360, width=480)
camera = mj.MjvCamera()
camera.lookat[:] = [.17, -.08, .83]
camera.distance, camera.azimuth, camera.elevation = .92, 42, -21
traces = [[] for _ in spans]
frames, errors = [], []
transfers = [[] for _ in spans[:-1]]
stroke_ids = [s["source_stroke_id"] for b in batches for s in b["strokes"]]
# Derive the synthetic paper plane from planned contact points.
contact = np.vstack([points[a:b+1] for a, b in spans]) + offset
plane = np.linalg.lstsq(np.c_[contact[:, :2], np.ones(len(contact))], contact[:, 2], rcond=None)[0]
# SVG paper coordinates run right and down. The right panel spans 60 x 40 mm.
scale = 6000
def inset(p):
    x, y = (p[:2] - offset[:2]) * scale
    return 492 + x, 60 + y

indices = [0.]
for i, delta in enumerate(np.diff(points, axis=0)):
    steps = max(1, int(np.ceil(np.linalg.norm(delta) / .025)))
    if np.linalg.norm(delta[:2]) > 1e-6 and not any(a <= i < b for a, b in spans):
        steps = max(steps, 2)
    indices.extend(np.linspace(i, i + 1, steps + 1)[1:])
for idx in indices:
    target = offset + [np.interp(idx, np.arange(len(points)), axis) for axis in points.T]
    for _ in range(120):
        mj.mj_forward(model, data)
        delta = target - data.site_xpos[tip]
        if np.linalg.norm(delta) < .0001:
            break
        jac = np.zeros((3, model.nv))
        mj.mj_jacSite(model, data, jac, None, tip)
        j = jac[:, v]
        step = j.T @ np.linalg.solve(j @ j.T + .0001 * np.eye(3), delta)
        data.qpos[q] = np.clip(data.qpos[q] + np.clip(step, -.12, .12), *limits.T)
    mj.mj_forward(model, data)
    actual = data.site_xpos[tip].copy()
    errors.append(float(np.linalg.norm(target - actual)))
    for trace, (a, b) in zip(traces, spans):
        if a <= idx <= b:
            trace.append(actual)
    for gap, ((_, prev_end), (next_start, _)) in enumerate(zip(spans, spans[1:])):
        if not prev_end < idx < next_start:
            continue
        start_xy = points[prev_end, :2] + offset[:2]
        travel = points[next_start, :2] + offset[:2] - start_xy
        fraction = (actual[:2] - start_xy) @ travel / (travel @ travel)
        if .05 <= fraction <= .95:
            transfers[gap].append(actual[2] - np.r_[actual[:2], 1.] @ plane)
    renderer.update_scene(data, camera=camera)
    scene = renderer.scene
    for trace in traces:
        for p1, p2 in zip(trace, trace[1:]):
            geom = scene.geoms[scene.ngeom]
            mj.mjv_initGeom(geom, mj.mjtGeom.mjGEOM_CAPSULE, np.zeros(3), np.zeros(3),
                            np.eye(3).ravel(), np.array([.03, .35, .95, 1.]))
            mj.mjv_connector(geom, mj.mjtGeom.mjGEOM_CAPSULE, .0005, p1, p2)
            scene.ngeom += 1
    frame = Image.new("RGB", (864, 360), "#1a2634")
    frame.paste(Image.fromarray(renderer.render()), (0, 0))
    draw = ImageDraw.Draw(frame)
    draw.rectangle((492, 60, 852, 300), fill="#faf9f4")
    for trace in traces:
        if len(trace) > 1:
            draw.line([inset(p) for p in trace], fill="#11509b", width=6, joint="curve")
    frames.append(frame)
renderer.close()

assert max(errors) < .0003, max(errors)
minimum_clearances = [float(min(gap)) for gap in transfers]
assert min(minimum_clearances) > .01, minimum_clearances
letter_groups = ((0, 2), (2, 4), (4, 5), (5, 6), (6, 8))
letter_bounds = []
for first, stop in letter_groups:
    xy = np.vstack(traces[first:stop])[:, :2]
    letter_bounds.append([xy.min(axis=0).tolist(), xy.max(axis=0).tolist()])
gaps = [b[0][0] - a[1][0] - .001 for a, b in zip(letter_bounds, letter_bounds[1:])]
assert min(gaps) > 0, gaps
frames.extend([frames[-1]]*12)
ffmpeg = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"
with subprocess.Popen([ffmpeg, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "864x360", "-r", "15", "-i", "-", "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", "-deadline", "realtime", "-cpu-used", "8", "-crf", "27", "-b:v", "0", str(out / "drawing.webm")], stdin=subprocess.PIPE) as encoder:
    for frame in frames:
        encoder.stdin.write(frame.tobytes())
    encoder.stdin.close()
    if encoder.wait():
        raise RuntimeError("Video encoding failed")
frames[-1].save(out / "poster.jpg", quality=93)
report = dict(renderer="MuJoCo " + mj.__version__, physical_execution=False,
              frames=len(frames), fps=15, rendered_batches=[b["id"] for b in batches],
              simulated_workcell_translation_m=offset.tolist(), max_tip_error_m=max(errors),
              measured_contact_samples=[len(t) for t in traces],
              stroke_ids=stroke_ids,
              trace_width_m=.001,
              transfer_interior_min_vertical_clearances_m=minimum_clearances,
              adjacent_letter_ink_gaps_m=gaps,
              sources={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (xml,plan_path)},
              limitations="Position-only kinematic replay with a virtual pen. Timing is illustrative. Only PAINT batches are replayed. Contact forces, collisions, dynamics and hardware performance were not validated.")
(out / "metrics.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
