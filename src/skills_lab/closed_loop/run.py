"""Run Astra on camera frames, then execute only the action returned by the model."""
import argparse
import datetime
import hashlib
import importlib
import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
from paths import ROOT
MODEL = "gpt-6.2-astra"
REASONING_EFFORT = "low"
TASKS = {
    "v1.0": "Draw one blue horizontal line following the reference.",
    "v1.1": "Write capital X in two strokes as in the reference.",
    "v1.2": "Write uppercase XENSE, left to right as in the reference, in eight strokes.",
    "v2.1": "Pick the cylinder, place it on the green target, release, withdraw and let it settle.",
    "v2.2": "Write uppercase XENSE as in the reference in eight separate physical contact strokes.",
    "v2.3": "Pick the red block, move it over the yellow rim, place it inside, release and withdraw.",
    "v2.4": "Form one upright stack: red cube on the table, green on red, yellow on green. Release, withdraw, and let it stand for two seconds.",
    "v2.5": "Pull the upper drawer open, put the red block inside it, let go, push the drawer closed, and withdraw the gripper.",
    "v2.6": "Assemble a sandwich on the plate: bottom bread first, lettuce on the bread, then top bread. Release, withdraw and let it settle for two seconds.",
    "v3.1": "Read the Gomoku board, choose the winning black move, and physically place one reserve stone. Verify the new board and return home.",
    "v3.2": "Play three black turns of Gomoku from the changing board. Block an immediate white win when required. Verify each placement and return home.",
    "v3.3": "Read the Chinese chess position. Choose and execute a legal non-capturing move for the side to play. Verify and return home.",
    "v3.4": "Read the Chinese chess position and choose a legal capture. Physically remove the opposing piece to the discard area, then move your piece. Verify and return home.",
    "v3.5": "Paint the Golden Gate Bridge as a two-color line drawing from the attached reference. Dip, change color, and withdraw the brush. Inspect the completed drawing.",
}
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def save_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def make_reference(version, path):
    sources = {
        "v1.0": ROOT / "experiments/v1/preview.svg",
        "v1.1": ROOT / "demo/g1d-x/preview.svg",
        "v1.2": ROOT / "demo/g1d-xense/preview.svg",
        "v2.2": ROOT / "demo/g1d-xense/preview.svg",
    }
    svg = ElementTree.parse(sources[version])
    image = Image.new("RGB", (660, 470), "white")
    draw = ImageDraw.Draw(image)
    draw.text((25, 4), "REFERENCE DESIGN / desired ink only  (normalized paper coordinates)", fill="#132b40")
    for i in range(11):
        x, y = 36 + 60 * i, 37 + 40 * i
        draw.line((x, 37, x, 437), fill="#dce2e4")
        draw.line((36, y, 636, y), fill="#dce2e4")
        draw.text((x, 21), str(i*100), fill="#546675", anchor="mt")
        draw.text((32, y), str(i*100), fill="#546675", anchor="rm")
    for line in svg.findall(".//{*}polyline"):
        pts = [tuple(map(float, pt.split(","))) for pt in line.get("points").split()]
        draw.line([(36 + 10*x,37 + 10*y) for x,y in pts],fill="#1f62a0", width=4, joint="curve")
    image.save(path)


def decide(prompt, image, reference, timeout=150):
    # This isolated workspace contains only the current public inputs. No model tool
    # call is accepted as a decision. The simulator and scorer run outside the CLI.
    with tempfile.TemporaryDirectory(prefix="astra-policy-") as temp:
        cwd = Path(temp)
        shutil.copyfile(HERE / "policy.txt", cwd / "policy.txt")
        shutil.copyfile(image, cwd / "observation.png")
        inputs = ["-i", str(cwd / "observation.png")]
        if reference:
            shutil.copyfile(reference, cwd / "reference.png")
            inputs.extend(["-i", str(cwd / "reference.png")])
        cmd = [
            "codex", "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral",
            "--skip-git-repo-check", "-s", "read-only", "-m", MODEL,
            "-c", f'model_reasoning_effort="{REASONING_EFFORT}"', "-c", 'web_search="disabled"',
            "-c", "features.shell_tool=false", "-c", "features.unified_exec=false",
            "-c", "features.plugins=false", "-c", "features.memories=false",
            "-c", f'model_instructions_file="{cwd / "policy.txt"}"',
            "--json", *inputs, "--", prompt,
        ]
        started = time.monotonic_ns()
        start_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        details = dict(model=MODEL, reasoning_effort=REASONING_EFFORT, request_utc=start_utc)
        try:
            proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            return dict(**details, decision_seconds=(time.monotonic_ns()-started)/1e9,
                        usage=None, error="Policy request timed out before a usage receipt", answer="")
        elapsed = (time.monotonic_ns() - started)/1e9
        ev = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        items = [e["item"] for e in ev if e["type"] == "item.completed"]
        tool_events = [e for e in ev if e.get("item", {}).get("type") not in (None, "agent_message", "reasoning")]
        answer = next((e["text"] for e in reversed(items) if e["type"] == "agent_message"), "")
        receipt = next((e.get("usage") for e in ev if e["type"] == "turn.completed"), None)
        thread = next((e["thread_id"] for e in ev if e["type"] == "thread.started"), None)
        result = dict(**details, answer=answer, thread_id=thread, usage=receipt,
                      decision_seconds=elapsed, tool_calls=len(tool_events))
        if proc.returncode or receipt is None:
            result["error"] = f"Policy request failed (CLI exit {proc.returncode}); inspect policy diagnostics"
            result["diagnostic"] = proc.stderr[-500:] + str([e for e in ev if e["type"] in ("error", "turn.failed")])[-500:]
        elif tool_events:
            result["error"] = "Policy response included tool activity; no command executed"
        return result


def encode(frames, fps, path):
    w,h=frames[0].size
    cmd = [FFMPEG, "-nostdin","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24",
           "-s",f"{w}x{h}","-r",str(fps),"-i","-","-an","-c:v","libvpx-vp9",
           "-row-mt","1","-threads","2","-deadline","realtime","-cpu-used","7","-crf","26","-b:v","0",str(path)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as out:
        for im in frames:
            out.stdin.write(im.convert("RGB").tobytes())
        out.stdin.close()
        if out.wait():
            raise RuntimeError("Action clip encode failed")


def task_adapter(version):
    adapters = {"v2.4": "stacking", "v2.5": "drawer", "v2.6": "sandwich",
                "v3.1": "gomoku", "v3.2": "gomoku", "v3.3": "xiangqi", "v3.4": "xiangqi", "v3.5": "bridge"}
    default = "writing" if version in {"v1.0", "v1.1", "v1.2", "v2.2"} else "manipulation"
    return importlib.import_module(adapters.get(version, default))


def run(version, seed, out, limit, max_seconds=None):
    module = task_adapter(version)
    adapter = module.__name__
    writing = adapter in {"writing", "bridge"}
    out.mkdir(parents=True,exist_ok=False)
    reference = out / "reference.png" if writing else None
    if version == "v3.5":
        module.make_reference(reference)
    elif reference:
        make_reference(version,reference)
    episode = module.begin(version,seed)
    setup = dict(version=version, seed=seed, model=MODEL, reasoning_effort=REASONING_EFFORT,
                 max_decisions=limit, max_seconds=max_seconds, adapter=adapter,
                 adapter_sha256=hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
                 usage_source="Robot policy CLI turn.completed usage only")
    save_json(out/"policy-run.json", setup)
    records, history = [], []
    stopped = "step_limit"
    deadline = time.monotonic() + max_seconds if max_seconds else None
    try:
        for i in range(limit):
            if deadline is not None and time.monotonic() >= deadline:
                stopped = "time_limit"
                break
            image, state = episode.observe()
            obs = out / f"obs-{i:02}.png"
            image.save(obs)
            prompt = ("Act now from the current attached sensor image. Return just one action JSON.\nGoal: "
                      +TASKS[version]+"\n"+episode.instructions
                      +"\nCurrent proprioception and calibrated observations: "+json.dumps(state)
                      +"\nActions actually attempted so far: "+json.dumps(history))
            if version == "v3.5":
                prompt += "\nThe second image is the public bridge drawing reference. Follow the episode's calibration and action interface."
            elif reference:
                prompt += ("\nThe second image is the desired drawing, not current ink. Its axes give public normalized "
                           "paper coordinates 0..1000. Read desired vertices from this reference by eye. "
                           "One stroke per turn. Complete and verify the requested strokes before finish.")
            elif version in ("v2.1", "v2.3"):
                prompt += "\nOnly use left panel pixel coordinates for object or target positions. Recheck the new image after every move."
            else:
                prompt += "\nUse the calibrated camera coordinates described above. Locate objects and destinations from the image. Recheck the new image after every action."
            # Retain the exact public text and image used for each decision.
            (out / f"input-{i:02}.txt").write_text(prompt)
            remaining = min(150, max(.1, deadline-time.monotonic())) if deadline else 150
            decision=decide(prompt,obs,reference,remaining)
            record=dict(index=i,obs=obs.name,proprioception=state,action_video=None,action_seconds=0,**decision)
            records.append(record)
            # Persist the provider receipt before any local IK, rendering or video encoding can fail.
            save_json(out/"steps.json", records)
            if decision.get("error"):
                record["rejected"] = decision["error"]
                save_json(out/"steps.json", records)
                stopped = "policy_error"
                break
            action = None
            try:
                answer = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', decision["answer"].strip())
                action = json.loads(answer)
                if not isinstance(action,dict):
                    raise ValueError("Expected an action object")
                frames = episode.act(action)
            except (ValueError, KeyError, TypeError) as exc:
                frames=[]
                record["rejected"]=str(exc)
            record["action"] = action
            if frames:
                clip = out / f"action-{i:02}.webm"
                encode(frames,episode.fps,clip)
                record.update(action_video=clip.name, action_seconds=len(frames)/episode.fps)
            history.append(dict(action=action,rejected=record.get("rejected")))
            save_json(out/"steps.json",records)
            print(version,i,round(record["decision_seconds"],2),action,record.get("rejected",""),flush=True)
            if action and "rejected" not in record and "finish" in (action.get("op"),action.get("type")):
                stopped="model_finish"
                break
            if len(records)>=3 and all("rejected" in r for r in records[-3:]):
                stopped="three_rejections"
                break
        terminal,_=episode.observe()
        terminal.save(out/"terminal.png")
        if stopped != "model_finish" and not version.startswith("v3."):
            # A limit ends the episode for scoring. It never counts as a model finish.
            episode.act({"type": "finish"} if writing else {"op": "finish"})
        result = episode.score()
        if writing and hasattr(episode, "save_evidence"):
            episode.save_evidence(out / "physics.csv.gz")
        if hasattr(episode, "save_artifacts"):
            episode.save_artifacts(out)
        receipts = [r["usage"] for r in records if r.get("usage") is not None]
        usage = {k:sum(u.get(k,0) for u in receipts) for k in sorted({k for u in receipts for k in u})}
        save_json(out/"result.json",dict(version=version,model=MODEL,reasoning_effort=REASONING_EFFORT,seed=seed,stopped=stopped,
                  calls=len(records),decision_seconds=sum(r["decision_seconds"] for r in records),
                  usage=usage, missing_usage_receipts=len(records)-len(receipts),
                  score=result))
    finally:
        episode.close()
    from videos import render_pair
    render_pair(out)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version",choices=TASKS)
    parser.add_argument("output",type=Path)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--max-decisions",type=int,default=18)
    parser.add_argument("--max-seconds",type=int,help="Wall-clock budget for policy calls and actions")
    args=parser.parse_args()
    if args.max_decisions < 1 or (args.max_seconds is not None and args.max_seconds < 1):
        parser.error("budgets must be positive")
    run(args.version,args.seed,args.output.resolve(),args.max_decisions,args.max_seconds)
