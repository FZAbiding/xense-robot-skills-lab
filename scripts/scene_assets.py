"""Restore the exact USD and R1-A7-D assets used by the reduced MuJoCo scenes."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = Path(os.environ.get("UNITREE_ASSETS_ROOT", ROOT / "artifacts/unitree-official"))
MANIFEST = json.loads((ROOT / "manifests/scene-assets.json").read_text())


def verified(path, entry):
    if not path.is_file() or path.stat().st_size != entry["size"]:
        return False
    digest = hashlib.sha256() if entry["sha256"] else hashlib.sha1(f"blob {entry['size']}\0".encode())
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest() == (entry["sha256"] or entry["blob"])


def restore(entry):
    path = OFFICIAL / "unitree_sim_isaaclab" / entry["path"]
    if verified(path, entry):
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    url = f"https://huggingface.co/datasets/{MANIFEST['dataset']}/resolve/{MANIFEST['revision']}/{quote(entry['path'])}"
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
    try:
        subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
                        "--max-time", "180", "--output", temporary, url], check=True)
        if not verified(temporary, entry):
            raise ValueError(f"Checksum mismatch: {entry['path']}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(restore, MANIFEST["files"]))
    print(f"Verified {len(MANIFEST['files'])} files in {OFFICIAL}")
