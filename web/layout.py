"""Shared static navigation for the site, including deeply linked trial pages."""
from html import escape
import json
from pathlib import Path
import posixpath

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "experiments/catalog.json").read_text())


SERIES = {
    "v1": ("unitree_robotskills", "书写实验"),
    "v2": ("unitree_robotskills", "环境交互实验"),
    "v3": ("unitree_robotskills", "G1-D 技能实验"),
    "v4": ("xense-robot-skills", "forward-04 本体实验"),
}


def experiment_title(version, name):
    repository, _ = SERIES[version.split(".")[0]]
    return f"{version} · {name} · {repository}"


def navigation(path, extra=()):
    def url(target):
        address, sep, anchor = target.partition("#")
        return posixpath.relpath(address, posixpath.dirname(path)) + sep + anchor

    def link(name, target):
        current = ' aria-current="page"' if target == path else ""
        return f'<a href="{escape(url(target))}"{current}>{escape(name)}</a>'

    def branch(name, members):
        return f'<details><summary>{name}</summary><div>{members}</div></details>'

    by_repository = {}
    for major, (repository, name) in SERIES.items():
        leaves = [link(row["version"] + " · " + row["title"],
                       "demo/closed-loop/index.html#" + row["version"].replace(".", "-"))
                  for row in CATALOG if row["version"].split(".")[0] == major]
        by_repository.setdefault(repository, []).append(branch(f"{major} {name}", "".join(leaves)))

    def group(name, target, items):
        return f'<section class="nav-group"><h2>{link(name,target)}</h2><div class="nav-items">{items}</div></section>'

    nav = group("机器人技能演示", "demo/index.html",
                link("演示列表", "demo/index.html#demos") + link("版本索引", "demo/index.html#versions") +
                link("中文学习文档", "learning.html") + link("实现结果声明", "demo/implementation.html") +
                "".join(link(*item) for item in extra))
    gallery = "demo/closed-loop/index.html"
    nav += group("Astra 视觉闭环实验", gallery, link("全部试次", gallery) +
                 link("模型与推理用量", gallery + "#usage"))
    nav += group("unitree_robotskills · v1–v3", gallery + "#v1-0",
                 "".join(by_repository["unitree_robotskills"]) +
                 link("v2 环境交互实验计划", "demo/v2/index.html") +
                 link("v3 G1-D 技能实验计划", "demo/v3/index.html") +
                 link("v3 G1-D 技能执行记录", "demo/v3/status.html"))
    nav += group("xense-robot-skills · v4", gallery + "#v4-2",
                 "".join(by_repository["xense-robot-skills"]))
    return nav


def page(title, body, path, *, main_class="", styles="", scripts=""):
    def url(target):
        return posixpath.relpath(target, posixpath.dirname(path))

    nav = navigation(path)
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} · Xense Robot Skills Lab</title><link rel="stylesheet" href="{url("web/site.css")}">{styles}
<script src="{url("web/nav.js")}" defer></script></head><body>
<aside class="rail"><div class="brand"><span>Xense Robotics</span><button type="button" aria-controls="navigation" aria-expanded="false">目录</button></div>
<nav id="navigation" aria-label="主导航">{nav}</nav></aside><main class="{main_class}">{body}</main>{scripts}</body></html>'''
