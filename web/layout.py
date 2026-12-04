"""Shared static navigation for the site, including deeply linked trial pages."""
from html import escape
import json
from pathlib import Path
import posixpath

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "experiments/catalog.json").read_text())


def page(title, body, path, *, main_class="", styles="", scripts=""):
    def url(target):
        address, sep, anchor = target.partition("#")
        return posixpath.relpath(address, posixpath.dirname(path)) + sep + anchor

    def link(name, target):
        current = ' aria-current="page"' if target == path else ""
        return f'<a href="{escape(url(target))}"{current}>{escape(name)}</a>'

    def branch(name, members):
        return f'<details><summary>{name}</summary><div>{members}</div></details>'

    series = []
    for major in dict.fromkeys(row["version"].split(".")[0] for row in CATALOG):
        titles = {"v1": "书写实验", "v2": "环境交互", "v3": "G1-D 技能"}
        leaves = []
        for row in CATALOG:
            v = row["version"]
            if v.split(".")[0] == major:
                leaves.append(link(v + " · " + row["title"], "demo/closed-loop/index.html#" + v.replace(".", "-")))
        series.append(branch(major + "　" + titles.get(major, "实验"), "".join(leaves)))

    def group(name, target, items):
        return f'<section class="nav-group"><h2>{link(name,target)}</h2><div class="nav-items">{items}</div></section>'

    nav = group("机器人技能演示", "demo/index.html", link("演示列表", "demo/index.html#demos") +
                link("版本索引", "demo/index.html#versions") + link("中文学习文档", "learning.html"))
    nav += group("Astra 视觉闭环实验", "demo/closed-loop/index.html", "".join(series) +
                 link("v2 实验计划", "demo/v2/index.html") + link("G1-D 实验计划", "demo/v3/index.html") +
                 link("v3 执行记录", "demo/v3/status.html") + link("模型与推理用量", "demo/closed-loop/index.html#usage"))
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · Xense Robot Skills Lab</title><link rel="stylesheet" href="{url("web/site.css")}">{styles}
<script src="{url("web/nav.js")}" defer></script></head><body>
<aside class="rail"><div class="brand"><span>Xense Robotics</span><button type="button" aria-controls="navigation" aria-expanded="false">目录</button></div>
<nav id="navigation" aria-label="主导航">{nav}</nav></aside><main class="{main_class}">{body}</main>{scripts}</body></html>'''
