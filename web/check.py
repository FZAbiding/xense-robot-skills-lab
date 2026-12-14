"""Check relative links, fragments, and all expected dual replays in the built site."""
from html.parser import HTMLParser
import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from layout import ROOT, CATALOG

DIST = ROOT / "dist"


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name == "id":
                self.ids.add(value)
            if name in ("href", "src", "poster", "data-file") and value:
                self.urls.append(value)


def verify(*, publicOnly=False):
    pages = {}
    errors = []
    internal = DIST / "demo-private"
    if publicOnly and internal.exists():
        raise SystemExit("Refusing to publish a mixed build")
    for file in DIST.rglob("*"):
        if file.is_symlink():
            errors.append(f"Unexpected symlink: {file}")
        if file.is_relative_to(internal):
            continue
        if file.name in {"development-plan.html", "process.html"} or "reports" in file.parts:
            errors.append(f"Unexpected archive page: {file}")
        if file.suffix in {".html", ".js", ".json", ".md", ".txt", ".css", ".py"}:
            content = file.read_text(errors="replace")
            for marker in ("demo-private", "development-plan.html", "自研技能开发计划", "xense-skills-roadmap",
                           "lab-status-2026-12-14", "v4-1-taccap-30mm.html", "研发过程归档",
                           '"session_id"', '"thread_id"', "file:///home/"):
                if marker in content:
                    errors.append(f"{file}: unexpected public content {marker}")
    for path in DIST.rglob("*.html"):
        links = Links()
        links.feed(path.read_text())
        pages[path] = links
        if "navigation" in links.ids:
            data = path.read_text()
            if "实现结果声明" not in data:
                errors.append(f"Missing declaration: {path}")
            if path.is_relative_to(internal) and ("自研技能开发计划" not in data or "研发过程归档" not in data):
                errors.append(f"Incomplete internal navigation: {path}")
    for path, links in pages.items():
        for url in links.urls:
            u = urlsplit(url)
            if u.hostname in {"127.0.0.1", "localhost"}:
                errors.append(f"{path.relative_to(DIST)}: local-only link {url}")
            if u.scheme or u.netloc:
                continue
            dest = (path.parent / unquote(u.path)).resolve() if u.path else path
            if dest.is_dir():
                dest = dest / "index.html"
            if not dest.is_file() or not dest.is_relative_to(DIST):
                errors.append(f"{path.relative_to(DIST)}: missing {url}")
            elif dest.suffix == ".html" and path.is_relative_to(internal) != dest.is_relative_to(internal):
                errors.append(f"{path.relative_to(DIST)}: cross-edition link {url}")
            elif u.fragment and dest in pages and unquote(u.fragment) not in pages[dest].ids:
                errors.append(f"{path.relative_to(DIST)}: unknown anchor {url}")
    manifest = json.loads((ROOT / "manifests/recordings.json").read_text())
    trials = [trial["run"] for trial in manifest["trials"]]
    for row in CATALOG:
        if "experiment" in row:
            experiment = json.loads((ROOT / row["experiment"]).read_text())
            evidence = ROOT / row["model_archive"]
            if set(experiment["trials"]) != {p.name for p in evidence.iterdir() if p.is_dir()}:
                errors.append(f"Model trial membership differs for {row['version']}")
            for slug in experiment["trials"]:
                if f"runs/{slug}/index.html" not in pages[DIST / "demo/closed-loop/index.html"].urls:
                    errors.append(f"Model trial missing from gallery: {slug}")
                trials.append(slug)
        if 'simulation_archive' not in row:
            continue
        registry = json.loads((ROOT / row['simulation_archive']).read_text())
        overview = DIST / 'demo' / row['baseline']
        gallery_links = pages[DIST / 'demo/closed-loop/index.html'].urls
        for slug in registry.get("model_trials", []):
            url = f"runs/{slug}/index.html"
            if url not in gallery_links or f"../closed-loop/{url}" not in pages[overview].urls:
                errors.append(f"Missing model trial: {slug}")
            trials.append(slug)
        for group in registry['groups']:
            for trial in group['trials']:
                slug = trial['id']
                url = f"runs/{slug}/index.html"
                if url not in gallery_links or f'../closed-loop/{url}' not in pages[overview].urls:
                    errors.append(f"Trial missing from gallery or version overview: {slug}")
                trials.append(slug)
    if len(set(trials)) != len(trials):
        errors.append("Trial IDs must be unique across versions and recording types")
    for slug in trials:
        entry = DIST / "demo/closed-loop/runs" / slug / "index.html"
        if entry not in pages or not {"fast.webm", "timed.webm"} <= set(pages[entry].urls):
            errors.append(f"Missing dual replay: {entry}")
    gallery = pages[DIST / "demo/closed-loop/index.html"]
    assert all(v["version"].replace(".", "-") in gallery.ids for v in CATALOG)
    editions = [DIST / "demo"]
    if not publicOnly and (ROOT / "web/private.py").exists():
        editions.append(internal)
        for name in ("development-plan.html", "process.html"):
            if internal / name not in pages:
                errors.append(f"Missing internal page: {name}")
    for edition in editions:
        for name in ("index.html", "implementation.html", "closed-loop/index.html"):
            if edition / name not in pages:
                errors.append(f"Missing {edition.name}/{name}")
        for slug in trials:
            run = edition / "closed-loop/runs" / slug
            if run / "index.html" not in pages or any(not (run / video).is_file() for video in ("fast.webm", "timed.webm")):
                errors.append(f"Missing replay in {edition.name}: {slug}")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"{len(pages)} pages, {len(CATALOG)} versions, {len(trials)} dual replays verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-only", dest="publicOnly", action="store_true")
    verify(publicOnly=parser.parse_args().publicOnly)
