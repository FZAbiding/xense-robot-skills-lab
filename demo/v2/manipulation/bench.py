"""Use the authored tabletop and frame mesh as visuals over the measured support collider."""

import hashlib
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from pxr import Usd, UsdGeom

ROOT = Path(__file__).resolve().parents[3]
ASSETS = Path(os.environ.get("UNITREE_ASSETS_ROOT", ROOT / "artifacts/unitree-official")) / "unitree_sim_isaaclab/assets/objects"


def write_stl(prim, transform, path):
    mesh = UsdGeom.Mesh(prim)
    xyz = np.asarray(mesh.GetPointsAttr().Get()) @ transform[:3, :3] + transform[3, :3]
    indices = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
    counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get())
    starts = counts.cumsum() - counts
    triangles = []
    for count in np.unique(counts):
        face = indices[starts[counts == count, None] + np.arange(count)]
        for j in range(1, count - 1):
            triangles.append(face[:, [0, j, j + 1]])
    corners = xyz[np.concatenate(triangles)]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    valid = np.linalg.norm(normals, axis=1) > 1e-12
    records = np.zeros(
        valid.sum(), dtype=[("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attribute", "<u2")]
    )
    records["vertices"] = corners[valid]
    records["normal"] = normals[valid] / np.linalg.norm(normals[valid], axis=1)[:, None]
    path.write_bytes(bytes(80) + len(records).to_bytes(4, "little") + records.tobytes())


def add_official_bench(tree, world, task):
    source = ASSETS / (
        "table_with_yellowbox.usd" if task == "box" else "PackingTable/PackingTable.usd"
    )
    model = Usd.Stage.Open(str(source))
    cache = (
        ROOT
        / "artifacts/v2-assets/bench-meshes"
        / hashlib.sha256(source.read_bytes()).hexdigest()[:16]
    )
    cache.mkdir(parents=True, exist_ok=True)
    colors = {"TableTop": ".73 .63 .46 1", "TableTopSide": ".32 .34 .35 1", "Body": ".34 .39 .42 1"}
    asset = tree.find("asset")
    workbench = ET.SubElement(
        world,
        "body",
        name="official_workbench",
        pos=".62099998 0 -.2",
        quat=".7071067812 0 0 .7071067812",
    )
    found = set()
    xform = UsdGeom.XformCache()
    for prim in Usd.PrimRange.Stage(model, Usd.TraverseInstanceProxies()):
        part = prim.GetName().removeprefix("M_HeavyDutyPackingTable_C01_")
        if part not in colors or not prim.IsA(UsdGeom.Mesh):
            continue
        found.add(part)
        stl = cache / (part + ".stl")
        if not stl.exists():
            write_stl(prim, np.asarray(xform.GetLocalToWorldTransform(prim)), stl)
        name = "bench_" + part
        ET.SubElement(asset, "mesh", name=name, file=str(stl))
        ET.SubElement(
            workbench,
            "geom",
            type="mesh",
            mesh=name,
            rgba=colors[part],
            contype="0",
            conaffinity="0",
            mass="0",
            group="2",
        )
    if found != colors.keys():
        raise ValueError(f"USD table is missing components: {colors.keys() - found}")
    world.find(".//geom[@name='table']").set("rgba", "0 0 0 0")
