"""Build an offline-readable Pages site from a pinned public evidence release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import tarfile
from urllib.parse import urlsplit

from markdown_it import MarkdownIt
from layout import ROOT, experiment_title, page

DIST = ROOT / "dist"
PIN = json.loads((ROOT / "manifests/dependencies.json").read_text())["unitree_robotskills"]
UPSTREAM = PIN["url"].removesuffix(".git") + "/blob/" + PIN["commit"] + "/"
DOCS = {"LEARNING.zh.md": "learning.html", "G1D_NEXT_PLAN.zh.md": "demo/v3/index.html",
        "V2_PLAN.zh.md": "demo/v2/index.html", "SIM_PLAN.zh.md": "sim-plan.html"}
ARCHIVE = json.loads((ROOT / "manifests/recordings.json").read_text())


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare_trials(bundle):
    if file_hash(bundle) != ARCHIVE["sha256"]:
        raise ValueError("Recording archive checksum mismatch")
    dest = DIST / "demo/closed-loop/runs"
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(bundle) as archive:
        archive.extractall(dest, filter="data")
    for trial in ARCHIVE["trials"]:
        for name, digest in trial["files"].items():
            if name in {"result.json", "steps.json", "timing-audit.json", "policy-run.json"}:
                if file_hash(ROOT / "experiments/records" / trial["run"] / name) != digest:
                    raise ValueError(f"Git evidence differs from release: {trial['run']}/{name}")
            if file_hash(dest / trial["run"] / name) != digest:
                raise ValueError(f"Invalid recording: {trial['run']}/{name}")


def document(source, target, *, output=None):
    text = source.read_text()
    plan_titles = {"demo/v2/index.html": ("v2", "环境交互实验计划"),
                   "demo/v3/index.html": ("v3", "G1-D 技能实验计划")}
    if target in plan_titles:
        _, newline, rest = text.partition("\n")
        text = "# " + experiment_title(*plan_titles[target]) + newline + rest
    body = MarkdownIt().enable("table").render(text)

    def resolve(match):
        href = match[1]
        u = urlsplit(href)
        if u.hostname in ("127.0.0.1", "localhost"):
            return 'href="' + posixpath.relpath("demo/index.html", posixpath.dirname(target)) + '"'
        if u.scheme or not u.path:
            return match[0]
        if u.path.startswith("skills/") or u.path == "docs/safety.zh.md":
            return 'href="' + UPSTREAM + href + '"'
        route = DOCS.get(u.path, u.path)
        path = posixpath.relpath(route, posixpath.dirname(target)) + ("#" + u.fragment if u.fragment else "")
        return f'href="{path}"'

    body = re.sub(r'href="([^"]+)"', resolve, body)
    out = output or DIST / target
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(page(text.splitlines()[0].lstrip("# "), "<article>" + body + "</article>", target))


def build(bundle, upstream, *, publicOnly=False):
    if subprocess.check_output(["git", "-C", upstream, "rev-parse", "HEAD"], text=True).strip() != PIN["commit"]:
        raise ValueError("Incorrect Unitree dependency revision")
    if DIST.exists():
        shutil.rmtree(DIST)  # dist is the dedicated, ignored build output.
    shutil.copytree(ROOT / "demo", DIST / "demo", ignore=shutil.ignore_patterns("__pycache__", "*.src.html"))
    shutil.copytree(ROOT / "experiments/evidence/artifacts", DIST / "artifacts")
    line = DIST / "artifacts/isaac-preflight/skill-smoke-XSi67z/ready"
    line.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "experiments/v1/preview.svg", line)
    for name in ("sandwich-assets.json",):
        shutil.copy2(ROOT / "src/skills_lab/closed_loop" / name, DIST / "demo/closed-loop")
    shutil.copy2(ROOT / "experiments/catalog.json", DIST / "demo/versions.json")
    (DIST / "assets").mkdir()
    for movie in (upstream / "assets").glob("demo_*.mp4"):
        shutil.copy2(movie, DIST / "assets")
    (DIST / "web").mkdir()
    for name in ("site.css", "home.css", "nav.js"):
        shutil.copy2(ROOT / "web" / name, DIST / "web")
    shutil.copy2(ROOT / "LICENSE", DIST)
    prepare_trials(bundle)
    from layout import CATALOG
    from simulation_reports import checksum_archive
    for entry in CATALOG:
        if "model_archive" in entry:
            evidence = ROOT / entry["model_archive"]
            verified = checksum_archive(evidence)
            files = {p.relative_to(evidence).as_posix() for p in evidence.glob("*/*") if p.is_file()}
            if files != verified:
                raise ValueError(f"Model evidence differs from manifest: {evidence}")
            for folder in sorted({(evidence / name).parent for name in files}):
                shutil.copytree(folder, DIST / "demo/closed-loop/runs" / folder.name)
    import gallery
    import status
    gallery.build()
    (DIST / "demo/v3").mkdir(exist_ok=True)
    status.publish()
    from statement import render
    summary = render(DIST / "demo")
    home = (ROOT / "web/index.src.html").read_text()
    home = home.replace("<!-- statement -->", summary)
    scripts = ''.join(f'<script src="{s}"></script>' for s in ("results/summary.js", "versions.js", "gallery.js"))
    (DIST / "demo/index.html").write_text(page("机器人技能演示", home, "demo/index.html", main_class="workbench",
        styles='<link rel="stylesheet" href="../web/home.css">', scripts=scripts))
    js = (ROOT / "web/gallery.js").read_text().replace("../skills/", UPSTREAM + "skills/")
    (DIST / "demo/gallery.js").write_text(js)
    for source, target in [("LEARNING.zh.md","learning.html"),("docs/unitree-study-notes.zh.md","unitree-notes.html"),
                           ("experiments/v2/plan.zh.md","demo/v2/index.html"),("experiments/v3/plan.zh.md","demo/v3/index.html"),
                           ("docs/SIM_PLAN.zh.md","sim-plan.html")]:
        document(ROOT / source, target)
    # Keep archival baseline links navigable using their original relative paths.
    for p in (DIST / "demo").rglob("*.html"):
        html = p.read_text()
        for old, new in DOCS.items():
            html = re.sub(r'href="(?:\.\./)*' + re.escape(old) + '"',
                          'href="' + os.path.relpath(DIST / new, p.parent) + '"', html)
        html = html.replace('<a href="http://127.0.0.1:8767/">交互查看 G1-D 模型</a> · ', '')
        p.write_text(html)
    (DIST / "index.html").write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Xense Robot Skills Lab</title><meta http-equiv="refresh" content="0;url=demo/index.html"><a href="demo/index.html">机器人技能演示</a></html>')
    (DIST / ".nojekyll").touch()
    if not publicOnly and (ROOT / "web/private.py").is_file():
        from private import buildInternal
        buildInternal(DIST, document)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / ".cache/recordings.tar.gz")
    parser.add_argument("--upstream", type=Path, default=ROOT / ".deps/unitree_robotskills")
    parser.add_argument("--public-only", dest="publicOnly", action="store_true")
    args = parser.parse_args()
    build(args.archive, args.upstream, publicOnly=args.publicOnly)
