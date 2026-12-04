"""Measure the official yellow-box table and author a separate tabletop-height box overlay."""

import hashlib
import json
import os
from pathlib import Path

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics

OUT = Path(__file__).resolve().parent / "box"
SOURCE = (
    OUT.parents[2]
    / "artifacts/unitree-official/unitree_sim_isaaclab/assets/objects/table_with_yellowbox.usd"
)


def center_top(stage, xy):
    """Intersect an upward vertical ray with the transformed top mesh at the box opening."""
    prim = next(
        p
        for p in Usd.PrimRange.Stage(stage, Usd.TraverseInstanceProxies())
        if p.GetName() == "M_HeavyDutyPackingTable_C01_TableTop"
    )
    mesh = UsdGeom.Mesh(prim)
    transform = np.asarray(UsdGeom.XformCache().GetLocalToWorldTransform(prim))
    vertices = np.asarray(mesh.GetPointsAttr().Get()) @ transform[:3, :3] + transform[3, :3]
    indices = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
    start = 0
    hits = []
    for count in mesh.GetFaceVertexCountsAttr().Get():
        face = vertices[indices[start : start + count]]
        start += count
        for i in range(1, count - 1):
            a, b, c = face[[0, i, i + 1]]
            basis = np.column_stack((b - a, c - a))
            if abs(np.linalg.det(basis[:2])) < 1e-12:
                continue
            uv = np.linalg.solve(basis[:2], xy - a[:2])
            if min(uv) >= 0 and uv.sum() <= 1:
                hits.append(float(a[2] + basis[2] @ uv))
    return max(hits)


def generate():
    OUT.mkdir(exist_ok=True)
    source = Usd.Stage.Open(str(SOURCE))
    stage = Usd.Stage.CreateInMemory()
    root = stage.DefinePrim("/Root", "Xform")
    stage.SetDefaultPrim(root)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    root.GetReferences().AddReference(str(SOURCE))
    walls = [
        p
        for p in root.GetChild("PackingTable_2").GetChildren()
        if p.IsA(UsdGeom.Mesh) and p.HasAPI(UsdPhysics.CollisionAPI)
    ]
    if len(walls) != 4:
        raise ValueError(f"Expected four collidable walls, found {len(walls)}")
    cache = UsdGeom.BBoxCache(0, ["default", "proxy", "render"])
    bounds = [cache.ComputeWorldBound(p).ComputeAlignedRange() for p in walls]
    xy = np.mean([r.GetMidpoint() for r in bounds], axis=0)[:2]
    table_z = center_top(stage, xy)
    heights = []
    for wall, bounds_before in zip(walls, bounds, strict=True):
        attr = wall.GetAttribute("xformOp:translate")
        parent_matrix = UsdGeom.XformCache().GetLocalToWorldTransform(wall.GetParent())
        dz = table_z - bounds_before.GetMin()[2]
        attr.Set(attr.Get() + parent_matrix.GetInverse().TransformDir(Gf.Vec3d(0, 0, dz)))
        cache.Clear()
        after = cache.ComputeWorldBound(wall).ComputeAlignedRange()
        if abs(after.GetMin()[2] - table_z) > 1e-6:
            raise ValueError(f"Incorrect wall bottom at {wall.GetPath()}")
        heights.append(
            dict(
                prim=str(wall.GetPath()),
                before_top=bounds_before.GetMax()[2],
                corrected_bottom=after.GetMin()[2],
                corrected_top=after.GetMax()[2],
            )
        )
    # Keep a portable relative USD reference in the checkout.
    relative = os.path.relpath(SOURCE, OUT)
    layer = stage.GetRootLayer()
    exported = Sdf.Layer.CreateAnonymous(".usda")
    exported.TransferContent(layer)
    exported.UpdateCompositionAssetDependency(str(SOURCE), relative)
    path = OUT / "table-with-raised-walls.usda"
    exported.Export(str(path))
    reopened = Usd.Stage.Open(str(path))
    if abs(center_top(reopened, xy) - table_z) > 1e-6:
        raise ValueError("Exported overlay could not resolve tabletop geometry")
    report = dict(
        asset=SOURCE.name,
        sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        original_meters_per_unit=UsdGeom.GetStageMetersPerUnit(source),
        composed_isaac_stage_meters_per_unit=1,
        sample_xy=xy.tolist(),
        tabletop_z_m=table_z,
        walls=heights,
        overlay=path.name,
    )
    (OUT / "usd-geometry.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Four walls checked; tabletop at {table_z:.6f} m inside the opening.")


if __name__ == "__main__":
    generate()
