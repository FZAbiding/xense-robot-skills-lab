"""Run with .venv/bin/python demo/v2/contact-writing/run.py."""
import csv
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

os.environ.setdefault("MUJOCO_GL", "egl")
import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw
from pxr import Usd, UsdGeom
from scipy.spatial import cKDTree

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
ART = ROOT / "artifacts/unitree-official"
XML = ART / "g1d-dex1-preview.xml"
TABLE = ART / "unitree_sim_isaaclab/assets/objects/PackingTable/PackingTable.usd"
PLAN = ROOT / "demo/g1d-xense/plan.json"
STROKES = ROOT / "demo/g1d-xense/strokes.json"
STROKE = json.loads(STROKES.read_text())
BATCHES = [b for b in json.loads(PLAN.read_text())["batches"] if b["phase"] == "PAINT"]
PATHS = []
for b in BATCHES:
    for s in b["strokes"]:
        PATHS.append(np.array([[p["x"], p["y"]] for p in b["action"][s["start"]:s["end"]+1]]))
assert len(PATHS) == 8
DT = .002
RADIUS = .0005
BASE = np.array([.29, -.205, .65])
OFFSETS = [[0, 0, 0], [.008, -.004, .003], [-.006, .007, -.002], [.004, .006, .005]]
ARM = ["right_" + name + "_joint" for name in
       ("shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow", "wrist_roll", "wrist_pitch", "wrist_yaw")]


def table_mesh(tree, world, offset):
    stage = Usd.Stage.Open(str(TABLE))
    mesh = next(p for p in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies())
                if p.GetName().endswith("_TableTop") and p.IsA(UsdGeom.Mesh))
    usd_mesh = UsdGeom.Mesh(mesh)
    matrix = UsdGeom.XformCache().GetLocalToWorldTransform(mesh)
    verts = np.array([matrix.Transform(p) for p in usd_mesh.GetPointsAttr().Get()])
    # Official asset's transformed tabletop bounds span 2.44 x 0.76 stage units.
    # Treat these coordinates as metres and position its top under our paper.
    top = verts[:, 2].max()
    verts = np.column_stack([.66 + verts[:, 1], verts[:, 0], BASE[2] - .001 + verts[:, 2] - top])
    verts += offset
    faces = []
    start = 0
    indices = list(usd_mesh.GetFaceVertexIndicesAttr().Get())
    for n in usd_mesh.GetFaceVertexCountsAttr().Get():
        face = indices[start:start+n]
        faces.extend((face[0], face[i], face[i+1]) for i in range(1, n-1))
        start += n
    ET.SubElement(tree.find("asset"), "mesh", name="worktop_mesh",
                  vertex=" ".join(map(str, verts.ravel())), face=" ".join(map(str, np.ravel(faces))))
    ET.SubElement(world, "geom", type="mesh", mesh="worktop_mesh", rgba=".27 .32 .37 1",
                  contype="0", conaffinity="0")


def model_for_run(offset):
    tree = ET.parse(XML).getroot()
    tree.find("compiler").set("meshdir", str(ART / "unitree_ros/robots/g1_d_description"))
    ET.SubElement(tree, "option", timestep=str(DT), integrator="implicitfast")
    world = tree.find("worldbody")
    for geom in world.iter("geom"):
        geom.attrib.update(contype="0", conaffinity="0")
    actuator = ET.SubElement(tree, "actuator")
    for body in world.iter("body"):
        body.set("gravcomp", "1")
        for joint in list(body.findall("joint")):
            if joint.get("name") not in ARM:
                body.remove(joint)
            else:
                joint.set("armature", ".06")
                ET.SubElement(actuator, "position", joint=joint.get("name"), kp="1800", kv="26")
    wrist = world.find(".//body[@name='right_wrist_yaw_link']")
    ET.SubElement(wrist, "geom", type="capsule", fromto=".115 0 .025 .115 0 -.077",
                  size=".002", rgba=".1 .6 1 1", contype="0", conaffinity="0")
    ET.SubElement(wrist, "geom", name="nib", type="sphere", pos=".115 0 -.08", size=str(RADIUS),
                  rgba=".04 .21 .54 1", condim="1", solref=".006 1", solimp=".9 .99 .0002")
    ET.SubElement(world, "geom", name="paper", type="box", pos=" ".join(map(str, BASE + offset + [.03,.02,-.0005])), size=".03 .02 .0005",
                  rgba=".96 .96 .92 1", condim="1", solref=".006 1", solimp=".9 .99 .0002")
    table_mesh(tree, world, offset)
    ET.SubElement(world, "light", pos="1 -1 2", dir="-.5 .4 -1")
    return mj.MjModel.from_xml_string(ET.tostring(tree, encoding="unicode"))


def commands():
    # Fixed workcell uses a flat local paper frame. Endpoints dwell while the
    # contact establishes/releases. All seven lateral transfers occur at 12 mm.
    prev = None
    for k, path in enumerate(PATHS):
        high = np.r_[path[0], .012]
        if prev is not None:
            yield high, "transfer", k-1, .45
        else:
            yield high, "start", k, .15
        yield np.r_[path[0], -.00034], "lower", k, .55
        yield np.r_[path[0], -.00034], "hold", k, .06
        for a, b in zip(path, path[1:]):
            yield np.r_[b, -.00034], "write", k, max(.012, np.linalg.norm(a-b)/.010)
        yield np.r_[path[-1], -.00034], "hold", k, .06
        prev = np.r_[path[-1], .012]
        yield prev, "lift", k, .25
        yield prev, "air", k, .05


def ik(model, ref, target, tip):
    for _ in range(90):
        mj.mj_fwdPosition(model, ref)
        delta = target - ref.geom_xpos[tip]
        if np.linalg.norm(delta) < 2e-7:
            break
        jac = np.zeros((3, model.nv))
        mj.mj_jacGeom(model, ref, jac, None, tip)
        dq = jac.T @ np.linalg.solve(jac @ jac.T + 1e-6*np.eye(3), delta)
        ref.qpos[:] = np.clip(ref.qpos + np.clip(dq, -.1, .1), *model.jnt_range.T)
    assert np.linalg.norm(delta) < 1e-5
    return ref.qpos.copy()


def dense(polyline, spacing=.00004):
    return np.vstack([np.linspace(a, b, max(2, math.ceil(np.linalg.norm(b-a)/spacing)+1))
                      for a, b in zip(polyline, polyline[1:])])


def distance_upper(a, b):
    # Directed distance to sampled vertices bounds distance to target polyline.
    # Add half source sample spacing to bound the unsampled source intervals.
    u, v = dense(a), dense(b)
    return float(max(cKDTree(v).query(u)[0].max(), cKDTree(u).query(v)[0].max()) + .00002)


def frame(renderer, model, data, traces, origin):
    camera = mj.MjvCamera()
    camera.lookat[:] = [.17, -.08, .85]
    camera.distance, camera.azimuth, camera.elevation = 1.13, 42, -20
    renderer.update_scene(data, camera=camera)
    im = Image.new("RGB", (864, 360), "#1a2634")
    im.paste(Image.fromarray(renderer.render()), (0, 0))
    draw = ImageDraw.Draw(im)
    draw.rectangle((492, 60, 852, 300), fill="#faf9f4")
    for trace in traces:
        if len(trace) > 1:
            draw.line([(492 + x*6000, 60 + y*6000) for x, y in trace], fill="#11509b", width=6, joint="curve")
    return im


def simulate(model, run, offset):
    origin = BASE + offset
    tip, paper = model.geom("nib").id, model.geom("paper").id
    ref, data = mj.MjData(model), mj.MjData(model)
    renderer = mj.Renderer(model, height=360, width=480) if run == 0 else None
    traces, forces, transfer_contacts = [], [], [0]*7
    labels = []
    counter = 0
    last = None
    on = False
    frames = []
    fname = f"trial-{run}.csv.gz"
    with gzip.open(OUT / fname, "wt", newline="") as stream:
        rows = csv.writer(stream)
        rows.writerow(["time_s","phase","index_0based","tip_bottom_height_m","paper_contact","normal_force_N","ink_u_m","ink_v_m"])
        for pos, phase, index, duration in commands():
            target = ik(model, ref, origin + pos + [0, 0, RADIUS], tip)
            if last is None:
                data.qpos[:] = target
                last = target
            count = math.ceil(duration/DT)
            for t in range(1, count+1):
                fraction = t/count
                if phase in {"lower", "lift", "transfer"}:
                    fraction = fraction**2 * (3 - 2*fraction)
                data.ctrl[:] = last + (target-last)*fraction
                mj.mj_step(model, data)
                # mj_step leaves contact geometry and constraint forces at pre-integration time.
                height = data.geom_xpos[tip, 2] - RADIUS - origin[2]
                hit = None
                force = 0.
                for ci, c in enumerate(data.contact):
                    if {c.geom1, c.geom2} == {tip, paper} and c.efc_address >= 0:
                        wrench = np.zeros(6)
                        mj.mj_contactForce(model, data, ci, wrench)
                        if wrench[0] > 0:
                            hit = c.pos[:2].copy() - origin[:2]
                            force = float(wrench[0])
                if hit is not None:
                    if not on:
                        traces.append([])
                        labels.append(index)
                    traces[-1].append(hit.tolist())
                    forces.append(force)
                    if phase == "transfer":
                        transfer_contacts[index] += 1
                on = hit is not None
                rows.writerow([round(counter*DT, 6),phase,index,round(height, 9),int(on),
                               round(force, 8),*(map(lambda v: round(v, 9), hit) if on else ("",""))])
                if renderer and counter % 34 == 0:
                    frames.append(frame(renderer, model, data, traces, origin))
                counter += 1
            last = target
    if renderer:
        renderer.close()
        frames[-1].save(OUT / "poster.jpg", quality=93)
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
        with subprocess.Popen([ffmpeg, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                               "-s", "864x360", "-r", "15", "-i", "-", "-c:v", "libvpx-vp9", "-deadline",
                               "realtime", "-cpu-used", "8", "-pix_fmt", "yuv420p", str(OUT/"replay.webm")],
                              stdin=subprocess.PIPE) as enc:
            for im in frames + [frames[-1]]*15:
                enc.stdin.write(im.tobytes())
            enc.stdin.close()
            assert enc.wait() == 0
    distances = [distance_upper(np.asarray(tr), path) for tr, path in zip(traces, PATHS) if len(tr)>1]
    passed = labels == list(range(8)) and len(distances)==8 and max(distances)<.001 and not any(transfer_contacts)
    return dict(offset_xyz_m=offset, trace_segments=len(traces), contact_segment_stroke_indices=labels,
                transfer_ink_samples=transfer_contacts, symmetric_hausdorff_upper_bounds_m=distances,
                normal_force_range_N=[min(forces),max(forces)] if forces else [],
                duration_s=counter*DT, series=fname, passed=passed)


def plot_curves(runs):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 1, figsize=(11, 5.7), sharex=True, constrained_layout=True)
    for i, run in enumerate(runs):
        with gzip.open(OUT/run["series"], "rt") as stream:
            values = np.genfromtxt(stream, delimiter=",", skip_header=1, usecols=[0, 3, 4, 5])
        time, height, contact, force = values.T
        axes[0].plot(time, height*1000, linewidth=.8, label=f"Trial {i}")
        axes[1].plot(time, contact, linewidth=.8)
        axes[2].plot(time, force, linewidth=.8)
    axes[0].legend(ncol=4, loc="upper right")
    for axis, label in zip(axes, ["Tip height (mm)", "Paper contact", "Normal force (N)"]):
        axis.set_ylabel(label)
        axis.grid(alpha=.18)
    axes[1].set_yticks([0, 1])
    axes[2].set_xlabel("Simulation time (s)")
    fig.savefig(OUT/"contact-curves.png", dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    runs = [simulate(model_for_run(offset), i, offset) for i, offset in enumerate(OFFSETS)]
    plot_curves(runs)
    result = dict(version="v2.2", engine="MuJoCo "+mj.__version__, passed=all(r["passed"] for r in runs),
                  physical_execution=False, timestep_s=DT, runs=runs, stroke_ids=[s["id"] for s in STROKE["strokes"]],
                  ink_width_m=.001, nib_radius_m=RADIUS, normal_overtravel_m=.00034, hover_height_m=.012,
                  paper_origin_fixed_world_m=BASE.tolist(), curves="contact-curves.png", robot_source_commit="de7f712acbe0b9dde77ca4e1c35183396c2a9b82",
                  table_dataset_commit="7df6282bb9524d1bf2f846636e6e9d2f684bbbed", timeseries_contact_pair=["nib","paper"],
                  limitations="Seven actuated right-arm joints with gravity compensation. Other joints fixed. "
                  "Only nib versus rigid flat paper collisions enabled. Known trial offsets shift paper and targets. "
                  "PackingTable tabletop is visual geometry, placed below the fixed paper. No grasp, ink rheology, "
                  "hardware or Isaac execution. PAINT centerlines retimed and flattened into the paper frame.",
                  hausdorff_method="Bidirectional nearest sampled vertex distance, plus 20 micrometres to bound continuous polylines (40 micrometre maximum arclength spacing).",
                  sources={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in [XML,TABLE,PLAN,STROKES]})
    (OUT/"result.json").write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(runs))
    assert result["passed"]
