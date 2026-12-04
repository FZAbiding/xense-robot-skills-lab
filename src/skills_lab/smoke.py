"""Exercise the observe / action / observe boundary without a model call."""
import tempfile
from pathlib import Path

from gomoku import rules
import writing
from paths import SKILLS_ROOT
from run import make_reference

assert Path(rules.__file__).resolve().is_relative_to(SKILLS_ROOT)
with tempfile.TemporaryDirectory() as temp:
    make_reference("v1.0", Path(temp) / "reference.png")
episode = writing.begin("v1.0", 42)
try:
    first, state = episode.observe()
    episode.act({"type": "finish"})
    last, _ = episode.observe()
    assert first.size == last.size and state
    print(f"Loaded {rules.__name__} from the pinned checkout; two {last.size} observations, zero policy requests.")
finally:
    episode.close()
