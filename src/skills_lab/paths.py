"""Dependency locations shared by experiment adapters."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS_ROOT = Path(os.environ.get("UNITREE_SKILLS_ROOT", ROOT / ".deps/unitree_robotskills"))
ASSETS = Path(os.environ.get("UNITREE_ASSETS_ROOT", ROOT / "artifacts/unitree-official"))
