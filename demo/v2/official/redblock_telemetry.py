"""Read stage wall bounds and PhysX extension link poses. Commands keep using stock sim_api."""

from sim_api.server import _t


def add_telemetry(server):
    from pxr import UsdGeom
    import omni.usd

    stage = omni.usd.get_context().get_stage()
    table = stage.GetPrimAtPath("/World/envs/env_0/PackingTable")
    boxes = {}
    cache = UsdGeom.BBoxCache(0, ["default", "render", "proxy"])
    from pxr import Usd

    for prim in Usd.PrimRange(table, Usd.TraverseInstanceProxies()):
        if prim.GetName() in {"Cube", "Cube_01", "Cube_02", "Cube_03"}:
            bounds = cache.ComputeWorldBound(prim).ComputeAlignedBox()
            boxes[str(prim.GetPath())] = [list(bounds.GetMin()), list(bounds.GetMax())]
    from omni.physx import get_physx_simulation_interface
    from omni.physx.bindings._physx import ContactEventType
    from pxr import PhysicsSchemaTools

    pairs = set()

    def observe(headers, data):
        for h in headers:
            pair = tuple(
                sorted(str(PhysicsSchemaTools.intToSdfPath(k)) for k in (h.actor0, h.actor1, h.collider0, h.collider1))
            )
            if not any("/Object" in path for path in pair):
                continue
            if h.type == ContactEventType.CONTACT_LOST:
                pairs.discard(pair)
            else:
                pairs.add(pair)

    server._box_contact_sub = get_physx_simulation_interface().subscribe_contact_report_events(
        observe
    )
    original = server._state

    def state(fields=None):
        result = original(fields)
        if fields and "box_probe" in fields:
            robot = server.env.scene["robot"]
            poses = _t(robot.data.body_link_pose_w)[0].cpu().tolist()
            result["box_probe"] = {
                "world_link_pose_xyzw": dict(zip(robot.data.body_names, poses)),
                "env_origin_world": _t(server.env.scene.env_origins)[0].cpu().tolist(),
                "world_bounds": boxes,
                "object_contact_pairs": sorted(pairs),
            }
        return result

    server._state = state
