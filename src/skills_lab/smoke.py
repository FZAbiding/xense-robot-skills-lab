"""Check scene I/O with no policy requests. --all initializes every archived task."""
import argparse
import tempfile
from pathlib import Path

from gomoku import rules
from paths import SKILLS_ROOT
from run import TASKS, make_reference, task_adapter


def check(version):
    episode = task_adapter(version).begin(version, 42)
    try:
        first, state = episode.observe()
        assert state and first.width > 0
        if version == "v1.0":
            episode.act({"type": "finish"})
            last, _ = episode.observe()
            assert first.size == last.size
        print(f"{version}: observation {first.size}, zero policy requests", flush=True)
    finally:
        episode.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    assert Path(rules.__file__).resolve().is_relative_to(SKILLS_ROOT)
    with tempfile.TemporaryDirectory() as temp:
        make_reference("v1.0", Path(temp) / "reference.png")
    for version in (TASKS if args.all else ["v1.0"]):
        check(version)
