#!/usr/bin/env bash
# Run a stock scene in a new evidence directory, e.g.
# bash demo/v2/official/launch-env.sh cylinder artifacts/isaac-preflight/v2-official/repeat-cylinder
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/../../.." && pwd)
cd "$repo"
source "${ISAAC_ACTIVATE:-artifacts/isaac-preflight/activate.sh}"
case "${1:-}" in
  cylinder) task=Isaac-PickPlace-Cylinder-G1D-Dex1-Joint ;;
  redblock) task=Isaac-PickPlace-RedBlock-G1D-Dex1-Joint ;;
  stack) task=Isaac-Stack-RgyBlock-G1D-Dex1-Joint ;;
  drawer) task=Isaac-Pick-Redblock-Into-Drawer-G1D-Dex1-Joint ;;
  sandwich) task=Isaac-Make-Sandwich-R1A7D-Dex1-Joint ;;
  *) echo 'Usage: launch-env.sh {cylinder|redblock|stack|drawer|sandwich} NEW_OUTPUT_DIR [probe options]' >&2; exit 2 ;;
esac
destination=${2:?Supply an unused evidence directory}
shift 2
export ISAACSIM_ASSET_ROOT=${ISAACSIM_ASSET_ROOT:-$repo/artifacts/nvidia-6.2}
if [[ $task == *Cylinder* ]]; then
  mkdir -p "$ISAACSIM_ASSET_ROOT"
  "$repo/.venv/bin/python" "$here/cache_warehouse.py" "$ISAACSIM_ASSET_ROOT"
fi
sdk_root=$(python -c 'from pathlib import Path; import unitree_sdk2py as u; print(Path(u.__file__).parent)')
if [[ ! -f "$sdk_root/utils/lib/crc_amd64.so" ]]; then
  # The pinned upstream wheel omits utils/lib. The loader uses __file__ to locate the native library.
  overlay="$repo/artifacts/isaac-preflight/v2-official/sdk-overlay"
  mkdir -p "$overlay"
  if [[ ! -d "$overlay/unitree_sdk2py" ]]; then cp -r "$sdk_root" "$overlay/"; fi
  native="$overlay/unitree_sdk2py/utils/lib/crc_amd64.so"
  mkdir -p "$(dirname "$native")"
  revision=65691c8a8bc53b98d3976dba4dbf9d5d20b2e7f5
  python -c 'import importlib.metadata as m,json,sys; assert json.loads(m.distribution("unitree-sdk2py").read_text("direct_url.json"))["vcs_info"]["commit_id"]==sys.argv[1]' "$revision"
  if [[ ! -f "$native" ]]; then
    curl --fail --location --retry 2 --output "$native.tmp" "https://raw.githubusercontent.com/unitreerobotics/unitree_sdk2_python/$revision/unitree_sdk2py/utils/lib/crc_amd64.so"
    mv "$native.tmp" "$native"
  fi
  echo "b136a91a7e99c5cf914f465e131f63c897a17107939184a6f85d1a57cf315ade  $native" | sha256sum --check
  export PYTHONPATH="$overlay${PYTHONPATH:+:$PYTHONPATH}"
fi
python -c 'from unitree_sdk2py.utils.crc import CRC; CRC()'
export TELEIMAGER_CONFIG="$here/physics-only.yaml"
exec taskset -c "${UNITREE_CPU_LIST:-0,2,4,6,8,10,12,14}" python "$here/probe.py" "$task" "$destination" "$@"
