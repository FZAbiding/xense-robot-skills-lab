"""Build each static replay page from its verified four-trial result."""

import argparse
import json
import math
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TASKS = {
    "cylinder": ("v2.1", "抓放圆柱", "右臂夹起自由圆柱，移到桌面目标区，松爪并撤手。"),
    "contact-writing": (
        "v2.2",
        "接触写 XENSE",
        "右臂沿八笔轨迹书写。笔尖实际接触纸面时才记录墨点。",
    ),
    "box": ("v2.3", "红块入盒", "右臂将红块提过盒沿，松爪后由盒底支撑。"),
}


def link(href, label):
    return f'<a href="{escape(href, quote=True)}">{escape(label)}</a>'


def native_section(task):
    if task == "contact-writing":
        return ""
    if task == "box":
        return (
            "<h2>Isaac 官方红块场景</h2><p>已加载原始场景并推进两个 PhysX 子步。 "
            + link("../official/redblock/step.json", "查看物理状态")
            + "</p>"
        )
    source = ROOT / "official/cylinder"
    results = [
        json.loads((source / f"seed-{seed}/result.json").read_text()) for seed in (8, 42, 9, 0)
    ]
    rows = []
    for run in results:
        seed = run["seed"]
        rows.append(
            f"<tr><td>{seed}</td><td>{run['maximum_bottom_lift_m'] * 1000:.1f} mm</td>"
            f"<td>{run['final_target_xy_error_m'] * 1000:.1f} mm</td>"
            f"<td>{run['settle_observation_s']:.2f} s</td>"
            f"<td>{link(f'../official/cylinder/seed-{seed}/result.json', '测量记录')}</td></tr>"
        )
    return (
        "<h2>Isaac 官方圆柱场景</h2>"
        "<p>四个初始摆位均抓起并放到目标区。按初始静置时长有三次通过；种子 0 "
        "延长等待后也满足连续 1 秒稳定的要求。原生接口提供位姿和关节读数，"
        "表面支撑由圆柱底面高度和静置轨迹推断。</p>"
        '<figure class="curves"><img src="isaac-trajectory.png" '
        'alt="种子 8 的 Isaac 圆柱平面轨迹与中心抬高曲线">'
        "<figcaption>种子 8 · Isaac 物体状态记录</figcaption></figure>"
        '<div class="scroll"><table><thead><tr><th>种子</th><th>底面最高离桌</th>'
        "<th>距目标中心</th><th>静置观测</th><th>数据</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div><p>"
        + link("../official/cylinder/seed-0-short-hold/result.json", "种子 0 初次静置记录")
        + " · "
        + link("../official/result.json", "官方场景启动与模型警告")
        + "</p>"
    )


def build(task):
    directory = ROOT / task
    result = json.loads((directory / "result.json").read_text())
    writing = task == "contact-writing"
    trials = result["runs"] if writing else result["trials"]
    if len(trials) != 4 or not all(t["passed" if writing else "success"] for t in trials):
        raise ValueError(f"{task} does not yet have four passing trials")
    if any(not (directory / f).is_file() for f in ("poster.jpg", "replay.webm")):
        raise ValueError(f"{task} replay not ready")
    version, title, caption = TASKS[task]
    headers = (
        ["初始摆位", "落笔段数", "空中墨点", "轨迹误差上界", "法向力峰值"]
        if writing
        else [
            "初始摆位",
            "物体抬高",
            "松爪后稳定",
            "所有角点在盒内" if task == "box" else "距目标中心",
            "接触与位姿",
        ]
    )
    rows = []
    for i, trial in enumerate(trials):
        label = "基准" if i == 0 else f"偏移 {i}"
        if writing:
            cells = [
                link(trial["series"], label),
                str(trial["trace_segments"]),
                str(sum(trial["transfer_ink_samples"])),
                f"{max(trial['symmetric_hausdorff_upper_bounds_m']) * 1000:.3f} mm",
                f"{trial['normal_force_range_N'][1]:.2f} N",
            ]
        else:
            position = trial["final_xyz_m"][:2]
            target = trial["target_xy_m"]
            cells = [
                label,
                f"{trial['max_lift_m'] * 1000:.1f} mm",
                f"{trial['stable_window_s']:.2f} s",
                "是" if task == "box" else f"{math.dist(position, target) * 1000:.1f} mm",
                link(trial["trajectory"], "轨迹 CSV"),
            ]
        rows.append("<tr>" + "".join(f"<td>{value}</td>" for value in cells) + "</tr>")
    if writing:
        scope = "纸面位姿已知，基座固定，启用笔尖与纸面的碰撞。四次运行均覆盖七次换笔。"
        additional = (
            '<figure class="curves"><img src="contact-curves.png" '
            'alt="各次试验笔尖高度、接触和法向力随时间变化">'
            "<figcaption>笔尖高度、接触状态和法向力</figcaption></figure>"
        )
    else:
        scope = (
            "使用官方 G1-D 与工作台外形。两块指垫和桌面代理碰撞体参与求解，"
            "其他机器人连杆及自碰撞未纳入本次验收。"
        )
        additional = ""
        if task == "box":
            scope += (
                " 原资产的盒壁上沿与桌面齐平。本回放将盒壁升高约 100 毫米，并在桌面上设置独立盒底。"
            )
            additional = (
                "<p>"
                + link("usd-geometry.json", "原版盒壁测量")
                + " · "
                + link("table-with-raised-walls.usda", "修正高度的 USD 层")
                + "</p>"
            )
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{version} · {title}</title><link rel="stylesheet" href="../results.css"></head><body><main>
<nav aria-label="演示导航">
{link("../../index.html#versions", "演示目录")}
{link("../index.html", "v2 计划与执行记录")}</nav>
<h1>{version} · {title}</h1><p>{caption}</p>
<figure><video src="replay.webm" poster="poster.jpg" controls playsinline
preload="metadata" aria-label="{title}的基准运行回放"></video>
<figcaption>基准运行 · MuJoCo 接触仿真</figcaption></figure>
<h2>四种摆位的 MuJoCo 验收结果</h2><div class="scroll"><table><thead><tr>
{"".join("<th>" + h + "</th>" for h in headers)}</tr></thead>
<tbody>{"".join(rows)}</tbody></table></div><p>{scope}</p>{additional}
{native_section(task)}
<footer>{link("result.json", "完整结果与模型设置")} ·
{link("run.py" if writing else "../manipulation/replay.py", "复跑脚本")}</footer>
</main></body></html>"""
    (directory / "index.html").write_text(page + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", nargs="+", choices=TASKS)
    for task in parser.parse_args().tasks:
        build(task)
