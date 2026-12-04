"""Run from the repository root with .venv/bin/python demo/g1d-first/render.py."""
import json
import hashlib
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw

out = Path(__file__).resolve().parent
root = out.parents[1]
source = root / "artifacts/isaac-preflight/skill-smoke-XSi67z/ready"
xml = root / "artifacts/unitree-official/g1d-dex1-preview.xml"
with tempfile.TemporaryDirectory() as scratch:
    config = json.loads((source / "device.json").read_text())
    config["storage"].update(directory=scratch, controller_lock=scratch + "/controller.lock")
    path = Path(scratch) / "config.json"
    path.write_text(json.dumps(config))
    run = subprocess.run([sys.executable, "-m", "skills.g1d_draw.src.main", "simulate",
                          "--config", str(path), "--job", str(source / "job.json")],
                         cwd=root, capture_output=True, text=True, check=True)
    execution = json.loads(run.stdout)
(out / "skill-result.json").write_text(json.dumps(execution, indent=2) + "\n")
batch = next(b for b in json.loads((source / "plan.json").read_text())["batches"] if b["phase"] == "PAINT")
stroke = batch["strokes"][0]
points = np.array([[p[k] for k in "xyz"] for p in batch["action"]])
offset = np.array([.29, -.205, .63])
tree = ET.parse(xml)
tree.find("compiler").set("meshdir", str(xml.parent / "unitree_ros/robots/g1_d_description"))
world = tree.find("worldbody")
wrist = world.find(".//body[@name='right_wrist_yaw_link']")
ET.SubElement(wrist, "site", name="pen_tip", pos=".115 0 -.08", size=".002", rgba=".1 .6 1 1")
ET.SubElement(wrist, "geom", type="capsule", fromto=".115 0 .025 .115 0 -.08",
              size=".003", rgba=".1 .6 1 1", contype="0", conaffinity="0")
ET.SubElement(world, "geom", type="box", pos=".32 -.185 .6475", size=".06 .04 .002",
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
trace, frames, errors = [], [], []
indices = np.interp(np.arange(64), [0, 14, 45, 59, 63], [0, stroke["start"], stroke["end"], 19, 19])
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
    if stroke["start"] <= idx <= stroke["end"]:
        trace.append(actual)
    renderer.update_scene(data, camera=camera)
    if len(trace) > 1:
        scene = renderer.scene
        geom = scene.geoms[scene.ngeom]
        mj.mjv_initGeom(geom, mj.mjtGeom.mjGEOM_CAPSULE, np.zeros(3), np.zeros(3),
                        np.eye(3).ravel(), np.array([.03, .35, .95, 1.]))
        mj.mjv_connector(geom, mj.mjtGeom.mjGEOM_CAPSULE, .0025, trace[0], trace[-1])
        scene.ngeom += 1
    frame = Image.fromarray(renderer.render())
    draw = ImageDraw.Draw(frame)
    draw.rounded_rectangle((12, 254, 163, 346), radius=6, fill="#f1f1e9")
    draw.text((21, 261), "PEN TRACE  /  TOP VIEW", fill="#203047")
    def inset(p):
        return (22 + (p[0] - offset[0])*2100, 332 - (p[1]-offset[1])*1100)
    if len(trace) > 1:
        draw.line([inset(p) for p in trace], fill="#195fcb", width=5)
    x, y = inset(actual)
    draw.ellipse((x-3, y-3, x+3, y+3), fill="#0783b8")
    frames.append(frame)
renderer.close()
frames[0].save(out / "drawing.gif", save_all=True, append_images=frames[1:], duration=80, loop=0)
report = dict(state=execution["state"], physical_execution=False, completed_strokes=execution["completed_strokes"],
              simulated_skill_run="skill-result.json", animation="drawing.gif", renderer="MuJoCo " + mj.__version__,
              frames=len(frames), requested_frame_ms=80, rendered_batch=batch["id"], contact_waypoints=[stroke["start"],stroke["end"]],
              simulated_workcell_translation_m=offset.tolist(), max_tip_error_m=max(errors),
              sources={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in (xml, source/"plan.json", source/"job.json")},
              limitations="Skill execution uses the synthetic backend. The animation re-solves only the PAINT batch on the G1-D mesh model with position-only IK and a virtual pen. Timing and paper placement are illustrative. Contact, force, collisions, tracking dynamics and hardware performance were not validated.")
(out / "result.json").write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report))
