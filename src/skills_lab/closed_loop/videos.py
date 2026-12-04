"""Render the fast and measured-latency replays of a recorded closed-loop run."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps

FPS = 25
CJK_FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"



def executable(name):
    return os.environ.get(name.upper()) or shutil.which(name) or name


def ffmpeg(*arguments):
    subprocess.run([executable("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-y", *map(str, arguments)], check=True)


def probe(filename, *arguments):
    command = [executable("ffprobe"), "-v", "error", "-of", "json", *arguments, str(filename)]
    return json.loads(subprocess.check_output(command))


def packets(filename):
    values = probe(filename, "-select_streams", "v:0", "-show_packets", "-show_data_hash",
                   "sha256", "-show_entries", "packet=pts_time,data_hash:format=duration")
    return float(values["format"]["duration"]), values["packets"]


def observation(filename, size):
    with Image.open(filename) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
    return ImageOps.pad(image, size, method=Image.Resampling.LANCZOS, color=(18, 20, 24))


def video_encoding():
    return ["-an", "-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "6",
            "-threads", "3", "-b:v", "0", "-crf", "10", "-pix_fmt", "yuv420p"]


def concat_file(path, entries):
    # Every input basename is generated here and contains only letters, numbers, dots or dashes.
    with path.open("w") as stream:
        stream.write("ffconcat version 1.0\n")
        for filename, ticks in entries:
            stream.write(f"file '{filename.name}'\nduration {ticks / FPS:.6f}\n")


def encode_still(work, name, frames):
    """Encode (image, held ticks) sparsely. The final picture occupies one 25 Hz tick."""
    entries = []
    for index, (image, ticks) in enumerate(frames):
        if ticks <= 0:
            continue
        path = work / f"{name}-{index}.png"
        image.save(path)
        entries.append((path, ticks))
    if entries[-1][1] > 1:
        path, ticks = entries.pop()
        entries.extend([(path, ticks - 1), (path, 1)])
    playlist = work / f"{name}.txt"
    concat_file(playlist, entries)
    result = work / f"{name}.webm"
    ffmpeg("-f", "concat", "-safe", "0", "-i", playlist, "-fps_mode", "vfr",
           "-enc_time_base", f"1:{FPS}", *video_encoding(), result)
    return result


def decision_frames(base, ticks, measured, font):
    for elapsed_ticks in range(0, ticks, FPS):
        image = base.copy()
        draw = ImageDraw.Draw(image)
        label = f"Astra 推理中   {elapsed_ticks / FPS:.0f} / {measured:.2f} 秒"
        bounds = draw.textbbox((0, 0), label, font=font)
        x, y = 12, 12
        draw.rounded_rectangle((x, y, x + bounds[2] - bounds[0] + 24,
                                y + bounds[3] - bounds[1] + 20), radius=7, fill="#15212d")
        draw.text((x + 12 - bounds[0], y + 10 - bounds[1]), label, font=font, fill="white")
        yield image, min(FPS, ticks - elapsed_ticks)


def finite_seconds(value):
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"Invalid duration {value!r}")
    return result


def render_pair(run_dir):
    """Return the timing audit and write fast.webm, timed.webm and timing-audit.json."""
    run_dir = Path(run_dir).resolve()
    steps = json.loads((run_dir / "steps.json").read_text())
    terminal = run_dir / "terminal.png"
    with Image.open(run_dir / steps[0]["obs"] if steps else terminal) as image:
        w, h = ImageOps.exif_transpose(image).size
    scale = min(1, 960 / w, 720 / h)
    # Preserve room for the subtitle even for small observation thumbnails.
    size = (max(320, int(w * scale) // 2 * 2), max(180, int(h * scale) // 2 * 2))
    font = ImageFont.truetype(CJK_FONT, max(16, min(27, size[0] // 28)))
    audit = {"fps": FPS, "size": size, "decision_clock": "Recorded monotonic end-to-end decision latency, from submitting the observation until the action was available, including any service or transport waits.",
             "wait_display": "Freeze the associated observation; elapsed label updates each second. Cumulative waits are rounded to the nearest 40 ms frame.",
             "action_clock": "Original clip playback speed, sampled at 25 Hz. Logged action_seconds is retained separately.",
             "initial_hold_seconds": 0.4, "terminal_hold_seconds": 1.0, "steps": []}
    with tempfile.TemporaryDirectory(prefix=".replay-", dir=run_dir) as temp_dir:
        work = Path(temp_dir)
        start = observation(run_dir / steps[0]["obs"] if steps else terminal, size)
        first = encode_still(work, "start", [(start, 10)])
        fast = [(first, 10)]
        timed = fast.copy()
        wait_ticks = 0
        wall_seconds = 0.
        fast_ticks = timed_ticks = 10
        for n, step in enumerate(steps):
            measured = finite_seconds(step["decision_seconds"])
            wall_seconds += measured
            next_ticks = math.floor(wall_seconds * FPS + 0.5)
            ticks = next_ticks - wait_ticks
            wait_ticks = next_ticks
            row = {"index": step["index"], "obs": step["obs"], "decision_seconds": measured,
                   "encoded_wait_seconds": ticks / FPS, "timed_wait_start": timed_ticks / FPS,
                   "action_video": step["action_video"], "action_seconds": finite_seconds(step["action_seconds"])}
            if ticks:
                base = observation(run_dir / step["obs"], size)
                wait = encode_still(work, f"wait-{n}", decision_frames(base, ticks, measured, font))
                timed.append((wait, ticks))
                timed_ticks += ticks
            row.update(fast_action_start=fast_ticks / FPS, timed_action_start=timed_ticks / FPS)
            if step["action_video"]:
                clip = work / f"action-{n}.webm"
                vf = (f"fps={FPS},scale={size[0]}:{size[1]}:force_original_aspect_ratio=decrease,"
                      f"pad={size[0]}:{size[1]}:(ow-iw)/2:(oh-ih)/2,setsar=1")
                ffmpeg("-i", run_dir / step["action_video"], "-map", "0:v:0", "-vf", vf,
                       *video_encoding(), clip)
                duration, frames = packets(clip)
                if not frames or abs(duration - len(frames) / FPS) > 0.002:
                    raise RuntimeError(f"Invalid normalized action clip {n}")
                fast.append((clip, len(frames)))
                timed.append((clip, len(frames)))
                fast_ticks += len(frames)
                timed_ticks += len(frames)
                row["encoded_action_seconds"] = len(frames) / FPS
                row["action_frames"] = len(frames)
            else:
                row.update(encoded_action_seconds=0, action_frames=0)
            audit["steps"].append(row)
        last = encode_still(work, "terminal", [(observation(terminal, size), FPS)])
        outputs = {}
        for name, entries in (("fast", fast), ("timed", timed)):
            entries.append((last, FPS))
            playlist = work / f"{name}-playlist.txt"
            concat_file(playlist, entries)
            path = work / f"{name}.webm"
            ffmpeg("-f", "concat", "-safe", "0", "-i", playlist, "-c", "copy", path)
            duration, frames = packets(path)
            desired = sum(t for _, t in entries) / FPS
            if abs(duration - desired) > 0.002:
                raise RuntimeError(f"{name} duration {duration} does not match {desired}")
            outputs[name] = {round(float(p["pts_time"]) * FPS): p["data_hash"] for p in frames}
            audit[name + "_seconds"] = duration
        for row in audit["steps"]:
            left, right = (round(row[k] * FPS) for k in ("fast_action_start", "timed_action_start"))
            for i in range(row["action_frames"]):
                if outputs["fast"][left + i] != outputs["timed"][right + i]:
                    raise RuntimeError("Action packets differ between fast and timed replay")
        audit.update(measured_wait_seconds=wall_seconds, encoded_wait_seconds=wait_ticks / FPS,
                     action_packet_hashes_match=True, duration_error_seconds=abs(
                         audit["timed_seconds"] - audit["fast_seconds"] - wall_seconds))
        if audit["duration_error_seconds"] > 0.5 / FPS + 1e-6:
            raise RuntimeError("Rendered waits disagree with the monotonic clock")
        (work / "timing-audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
        for name in ("fast.webm", "timed.webm", "timing-audit.json"):
            os.replace(work / name, run_dir / name)
    return audit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir")
    print(json.dumps(render_pair(parser.parse_args().run_dir), ensure_ascii=False, indent=2))
