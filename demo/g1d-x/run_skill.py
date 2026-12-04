"""Compile and simulate the two-stroke X with the repository's offline fixtures."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from skills.g1d_draw.src.workflow import initialize_task, prepare_task


def main():
    output = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        inputs = work / "inputs"
        ready = work / "ready"
        initialize_task(inputs, simulation=True)
        prepare_task(
            config_path=inputs / "device.json",
            measurements_path=inputs / "measurements.json",
            strokes_path=output / "strokes.json",
            job_id="g1d-v1-1-uppercase-x",
            output=ready,
            simulation=True,
        )
        run = subprocess.run(
            [sys.executable, "-m", "skills.g1d_draw.src.main", "simulate",
             "--config", str(ready / "device.json"), "--job", str(ready / "job.json")],
            cwd=output.parents[1], check=True, capture_output=True, text=True,
        )
        result = json.loads(run.stdout)
        if (result["state"], result["completed_strokes"], result["parked"],
                result["physical_execution"]) != ("job_completed", 2, True, False):
            raise RuntimeError(f"Unexpected skill result: {result}")
        for name in ("plan.json", "preview.svg"):
            shutil.copyfile(ready / name, output / name)
        (output / "skill-result.json").write_text(run.stdout)
        print(f'{result["state"]}, {result["completed_strokes"]} strokes, parked')


if __name__ == "__main__":
    main()
