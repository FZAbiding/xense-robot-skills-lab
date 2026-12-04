"""Launch and step one Unitree stock task inside the activated Isaac environment."""
import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import zmq

parser = argparse.ArgumentParser()
parser.add_argument("task")
parser.add_argument("run_dir", type=Path)
parser.add_argument("--launcher", default="sim_main.py")
parser.add_argument("--deadline", default=300, type=int)
parser.add_argument("--hold", type=int, default=0, help="Allow a second local client to run an experiment after the stock checks")
args = parser.parse_args()
args.run_dir.mkdir(exist_ok=False, parents=True)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
expected_robot = "r1a7d" if "R1A7D" in args.task else "g1d"
cmd = [sys.executable, "-u", "-X", "faulthandler", args.launcher, "--task", args.task,
       "--robot_type", expected_robot, "--enable_dex1_dds",
       "--device", "cpu", "--no_render", "--visualizer", "none", "--camera_include", "none", "--livestream_type", "0", "--sim_api",
       "--sim_api_mode", "stepped", "--sim_api_port", str(port)]
(args.run_dir / "command.json").write_text(json.dumps(cmd, indent=2))
with (args.run_dir / "sim.log").open("w") as log, zmq.Context() as ctx:
    def request(command, payload, timeout_ms):
        with ctx.socket(zmq.REQ) as c:
            c.linger = 0
            c.rcvtimeo = timeout_ms
            c.connect(f"tcp://127.0.0.1:{port}")
            c.send_json(dict(id=command, cmd=command, args=payload))
            return c.recv_json()
    proc = subprocess.Popen(cmd, cwd=os.environ["UNITREE_SIM_REPO"], stdout=log,
                            stderr=subprocess.STDOUT, env={**os.environ, "UNITREE_SIM_DDS_IFACE":"lo"}, start_new_session=True)
    try:
        deadline = time.monotonic() + args.deadline
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                manifest = request("manifest", {}, 1500)
                break
            except zmq.Again:
                pass
        else:
            raise RuntimeError(f"startup incomplete, exit={proc.poll()}")
        (args.run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
        assert manifest["ok"] and manifest["data"]["task"] == args.task
        assert manifest["data"]["robot_type"] == expected_robot and "dex1" in manifest["data"]["end_effector_dds"]
        assert manifest["tick"] == 0
        for name, command, payload in [("initial", "get_state", {}), ("step", "step", {"n":1})]:
            response = request(command, payload, 60000)
            (args.run_dir / f"{name}.json").write_text(json.dumps(response, indent=2))
            assert response["ok"]
        assert response["tick"] == 1 and response["data"]["steps"] == 1
        print("Verified manifest and control step", flush=True)
        until = time.monotonic() + args.hold
        while time.monotonic() < until and proc.poll() is None and not (args.run_dir/"release").exists():
            time.sleep(1)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGINT)
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
