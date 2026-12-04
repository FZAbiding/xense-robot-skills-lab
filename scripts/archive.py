"""Package completed trials for the public release; originals stay in runs/."""
import argparse
import hashlib
import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def archive(source, output):
    manifest = []
    with tarfile.open(output, "w:gz", compresslevel=2) as tar:
        for folder in sorted(source.iterdir()):
            if not (folder / "timing-audit.json").exists():
                continue
            result = json.loads((folder / "result.json").read_text())
            hashes = {}
            for path in sorted(folder.iterdir()):
                if not path.is_file() or path.name == "index.html":
                    continue
                data = path.read_bytes()
                if path.name == "steps.json":
                    steps = json.loads(data)
                    for step in steps:
                        step.pop("thread_id", None)
                        step.pop("diagnostic", None)
                    data = (json.dumps(steps, ensure_ascii=False, indent=2) + "\n").encode()
                entry = tarfile.TarInfo(f"{folder.name}/{path.name}")
                entry.size = len(data)
                entry.mtime = int(path.stat().st_mtime)
                tar.addfile(entry, io.BytesIO(data))
                hashes[path.name] = hashlib.sha256(data).hexdigest()
            for required in ("fast.webm", "timed.webm", "terminal.png", "result.json", "steps.json"):
                if required not in hashes:
                    raise ValueError(f"{folder.name} missing {required}")
            manifest.append(dict(run=folder.name, version=result["version"], files=hashes))
    return {"tag": "evidence-v1-v3", "asset": output.name, "sha256": digest(output), "trials": manifest}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    index = archive(args.source, args.output)
    (ROOT / "manifests/recordings.json").write_text(json.dumps(index, indent=2) + "\n")
