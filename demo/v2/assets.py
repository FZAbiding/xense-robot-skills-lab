"""Inventory the pinned Unitree asset groups. --fetch downloads one version's missing files."""
import argparse
import hashlib
from pathlib import Path

from huggingface_hub import HfApi, hf_hub_download

DATASET = "unitreerobotics/unitree_sim_isaaclab_usds"
REVISION = "7df6282bb9524d1bf2f846636e6e9d2f684bbbed"
SIM = Path(__file__).resolve().parents[2] / "artifacts/unitree-official/unitree_sim_isaaclab"
ROBOTS = ("urdf/g1_d_description", "urdf/r1_d_description", "urdf/h2d_description", "urdf/r1_7a_description")
TABLE = ("objects/PackingTable",)
BLOCKS = ("objects/small_warehouse_digital_twin", "objects/table_with_yellowbox.usd")
GROUPS = {
    "v2.1": ROBOTS + TABLE,
    "v2.2": ROBOTS + TABLE,
    "v2.3": ROBOTS + BLOCKS,
    "v2.4": ROBOTS + BLOCKS,
    "v2.5": ROBOTS + ("objects/small_warehouse", "objects/drawers"),
    "v2.6": ROBOTS + ("scenes/make_sandwich",),
}


def matches_file(path, entry):
    if not path.is_file() or path.stat().st_size != entry.size:
        return False
    if entry.lfs:
        digest = hashlib.sha256()
        expected = entry.lfs.sha256
    else:
        digest = hashlib.sha1(f"blob {entry.size}\0".encode())
        expected = entry.blob_id
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=GROUPS)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--asset-root", type=Path, default=SIM / "assets",
                        help="Existing asset directory named assets; dataset layout is preserved")
    args = parser.parse_args()
    if args.fetch and not args.version:
        parser.error("--fetch requires --version")
    asset_root = args.asset_root.resolve(strict=True)
    if asset_root.name != "assets" or not asset_root.is_dir():
        parser.error("--asset-root must be an existing directory named assets")
    catalog = HfApi().dataset_info(DATASET, revision=REVISION, files_metadata=True).siblings
    groups = GROUPS[args.version] if args.version else dict.fromkeys(p for group in GROUPS.values() for p in group)
    print(f"{DATASET}@{REVISION} -> {asset_root}")
    print("paths | verified/total | remote MB | missing or changed MB")
    for group in groups:
        prefix = "assets/" + group
        entries = [f for f in catalog if f.rfilename == prefix or f.rfilename.startswith(prefix + "/")]
        if not entries:
            raise ValueError(f"Empty asset selection: {group}")
        pending = [f for f in entries if not matches_file(asset_root.parent / f.rfilename, f)]
        print(f"{group} | {len(entries)-len(pending)}/{len(entries)} | "
              f"{sum(f.size for f in entries)/1e6:.2f} | {sum(f.size for f in pending)/1e6:.2f}", flush=True)
        if args.fetch:
            for f in pending:
                target = asset_root.parent / f.rfilename
                hf_hub_download(DATASET, f.rfilename, repo_type="dataset", revision=REVISION,
                                local_dir=asset_root.parent, force_download=target.exists())
                if not matches_file(target, f):
                    raise RuntimeError(f"Checksum mismatch: {target}")


if __name__ == "__main__":
    main()
