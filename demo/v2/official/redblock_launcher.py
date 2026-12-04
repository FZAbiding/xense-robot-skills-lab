"""Run the pinned Unitree sim_main entry point with our composed worktop and link telemetry."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STOCK = Path(os.environ["UNITREE_SIM_REPO"]).resolve()
sys.path[:0] = [str(STOCK), str(HERE)]
source_path = STOCK / "sim_main.py"
source = source_path.read_text()
changes = {
    "env_cfg = _create_env_cfg()\n": (
        "env_cfg = _create_env_cfg()\n"
        "if os.environ.get('BOX_FIXED_ROOT') == '1':\n"
        "    env_cfg.scene.robot.spawn.articulation_props.fix_root_link = True\n"
        "env_cfg.scene.object.spawn.activate_contact_sensors = True\n"
        "assert args_cli.task == 'Isaac-PickPlace-RedBlock-G1D-Dex1-Joint'\n"
        f"env_cfg.scene.packing_table.spawn.usd_path = {str(HERE.parent / 'box/table-with-raised-walls.usda')!r}\n"
    ),
    "                    sim_api.start()": (
        "                    from redblock_telemetry import add_telemetry\n"
        "                    add_telemetry(sim_api)\n"
        "                    sim_api.start()"
    ),
}
for anchor, replacement in changes.items():
    assert source.count(anchor) == 1
    source = source.replace(anchor, replacement)
exec(
    compile(source, str(source_path), "exec"),
    {"__name__": "__main__", "__file__": str(source_path)},
)
