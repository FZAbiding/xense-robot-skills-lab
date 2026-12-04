"""Check relative links, fragments, and all expected dual replays in the built site."""
from html.parser import HTMLParser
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


def verify():
    pages = {}
    for path in DIST.rglob("*.html"):
        links = Links()
        links.feed(path.read_text())
        pages[path] = links
    errors = []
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
            elif u.fragment and dest in pages and unquote(u.fragment) not in pages[dest].ids:
                errors.append(f"{path.relative_to(DIST)}: unknown anchor {url}")
    manifest = json.loads((ROOT / "manifests/recordings.json").read_text())
    for trial in manifest["trials"]:
        entry = DIST / "demo/closed-loop/runs" / trial["run"] / "index.html"
        if entry not in pages or not {"fast.webm", "timed.webm"} <= set(pages[entry].urls):
            errors.append(f"Missing dual replay: {entry}")
    gallery = pages[DIST / "demo/closed-loop/index.html"]
    assert all(v["version"].replace(".", "-") in gallery.ids for v in CATALOG)
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"{len(pages)} pages, {len(CATALOG)} versions, {len(manifest['trials'])} dual replays verified.")


if __name__ == "__main__":
    verify()
