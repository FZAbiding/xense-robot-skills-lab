"""Regenerate the static closed-loop gallery from completed local recordings."""
import html
import json
from pathlib import Path
from urllib.parse import quote

from layout import ROOT as LAB, CATALOG, experiment_title, page
from inference_metrics import USAGE_NOTE, inference_metrics, number, token_total
from simulation_reports import FIXED_MODES, build_reports

ROOT = LAB / "dist/demo/closed-loop"
LEGACY_POLICY = json.loads((ROOT / "evidence/legacy-inference.json").read_text())

VERSIONS = {row["version"]: (row["title"], row.get("baseline")) for row in CATALOG}
WRITING = {"v1.0", "v1.1", "v1.2", "v2.2"}
STOP = {"time_limit":"达到时间上限", "policy_error":"策略请求失败", "model_finish": "模型提交完成", "step_limit": "达到决策上限", "three_rejections": "连续三次动作被拒绝"}



def esc(value):
    return html.escape(str(value), quote=True)


def anchor(version):
    return version.replace(".", "-")


def write(path, content):
    tmp = path.with_suffix(".html.tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def effort(folder, result):
    if result.get("reasoning_effort"):
        return result["reasoning_effort"]
    if folder.name in LEGACY_POLICY["runs"]:
        return LEGACY_POLICY["reasoning_effort"]
    return "未记录"


def task_usage_table(groups):
    rows = []
    for version, trials in groups.items():
        if not trials:
            continue
        configs = sorted({f'{r["model"]} / {effort(folder, r)}' for folder, r, _ in trials})
        usage = [r.get("usage") or {} for _, r, _ in trials]
        def aggregate(key):
            return sum(u[key] for u in usage) if all(key in u for u in usage) else None
        totals = [token_total(u) for u in usage]
        total = sum(totals) if None not in totals else None
        cells = (version + " · " + VERSIONS[version][0], "、".join(configs), str(len(trials)),
                 number(aggregate("input_tokens")), number(aggregate("output_tokens")), number(total))
        rows.append("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in cells) + "</tr>")
    return ('<p>每项合计该版本已归档的成功和失败试次。</p><div class="scroll"><table><thead><tr>'
            '<th>任务</th><th>模型 / 推理强度</th><th>试次</th><th>输入</th><th>输出</th><th>总 token</th>'
            '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div><p>' + USAGE_NOTE + '</p>')


def status(result):
    score = result["score"]
    passed = score.get("passed", score.get("success")) is True
    finish = result.get("stopped") == "model_finish"
    label = "通过" if passed and finish else ("物理达标，模型未完成" if passed else "未通过")
    return f'<span class="status {"pass" if passed and finish else "fail"}">{label}</span>'


def local_link(path, label):
    return f'<a href="{quote(path)}">{esc(label)}</a>'


def evidence_links(folder):
    files = [("steps.json", "逐步记录"), ("result.json", "评分 JSON"), ("timing-audit.json", "视频计时核对"),
             ("client-actions.json", "20 维观测和客户端动作"), ("trajectory.json", "独立评分的物理轨迹"),
             ("terminal.png", "终态观测"), ("reference.png", "书写参考图"), ("setup.json", "本试次场景及控制参数"),
             ("contact-ink.json", "接触墨迹坐标与颜色"), ("annotation-ink-overlay.png", "标注与实测墨迹"),
             ("policy-run.json", "策略配置与场景代码摘要"), ("withdrawal-check.json", "夹爪撤离复核"), ("plate-inspection.json", "终态各层支撑力复核"), ("environment.py", "归档的场景实现")]
    links = [local_link(f, label) for f, label in files if (folder / f).is_file()]
    for f in sorted(folder.glob("physics*")):
        if f.is_file():
            links.append(local_link(f.name, "物理轨迹 · " + f.name))
    return '<div class="links">' + "".join(links) + "</div>"


def verdict_details(score):
    parts = []
    for key, name, unit, factor in [
        ("expected_strokes","目标笔画","","1"), ("measured_contact_segments","实测接触段","","1"),
        ("lateral_transfer_ink_samples","移笔墨点","","1"), ("maximum_lift_m","最大抬升"," mm","1000"),
        ("continuous_stable_s","连续稳定"," s","1")]:
        if isinstance(score.get(key), (float, int)):
            parts.append(f"{name} {score[key] * float(factor):g}{unit}")
    if "minimum_last_1s_lift_m" in score:
        parts.extend([f"最大抬升 {score['peak_lift_m'] * 1000:.1f} mm",
                      f"最后 1 秒最低抬升 {score['minimum_last_1s_lift_m'] * 1000:.1f} mm"])
        for key, label in [("last_1s_both_gel_contacts", "两侧指尖持续接触"), ("last_1s_no_table_contact", "持续离桌")]:
            parts.append(label + ("通过" if score[key] else "未通过"))
    if score.get("holding-arms"):
        arms = {"left": "左臂", "right": "右臂"}
        parts.append("末秒持物：" + "、".join(arms[a] for a in score["holding-arms"]))
    offsets = score.get("adjacent_xy_offsets_m")
    if offsets:
        parts.append("相邻两层水平偏差 " + "、".join(f"{1000 * x:.1f}" for x in offsets) + " mm")
    if "opening_success" in score:
        for key, label in (("opening_success", "拉开"), ("deposit_success", "入屉"), ("closing_success", "推回")):
            parts.append(label + ("通过" if score[key] else "未通过"))
        parts.append(f"最大开距 {1000 * score['maximum_drawer_displacement_m']:.1f} mm")
        parts.append(f"最终距关闭位置 {1000 * abs(score['final_drawer_displacement_m']):.1f} mm")
    if "single_bread_on_plate" in score:
        parts.append("底层面包上盘" + ("通过" if score["single_bread_on_plate"] else "未通过"))
        parts.append(f"双指夹起 {len(score['bilateral_grasp_and_lift'])}/3 件")
        parts.append("三层接触顺序" + ("正确" if score["final"]["ordered"] else "未达标"))
    bounds = score.get("per_stroke_symmetric_hausdorff_upper_m") or []
    if bounds:
        parts.append(f"最大笔迹误差上界 {1000 * max(bounds):.3f} mm")
    if "completed_turns" in score:
        parts.append(f"已复核 {score['completed_turns']} 个黑方回合")
        for turn in score.get("turns", []):
            prefix = f"第 {turn['turn']} 手"
            delta = turn.get("error_m")
            parts.append(prefix + ("通过" if turn["passed"] else "未通过") +
                         (f"，落点偏差 {1000 * delta:.2f} mm" if delta is not None else ""))
    if "selected_move" in score:
        source, dest = score["selected_move"]
        if source and dest:
            parts.append(f"走法 {source} → {dest}")
        for key, label in (("initial_read_correct", "起始读盘"), ("legal_move", "规则"),
                           ("captured_disk_in_discard", "弃子入区"), ("final_read_correct", "末态读盘")):
            if score.get(key) is not None:
                parts.append(label + ("通过" if score[key] else "未通过"))
        delta = score.get("final_target_error_squares")
        if delta is not None:
            parts.append(f"落点偏差 {delta:.3f} 格")
        parts.append(f"稳定 {score['stable_s']:.2f} s")
    if "pooled_mainline_coverage" in score:
        parts.append(f"双色主线覆盖率 {score['pooled_mainline_coverage']:.1%}")
        labels = {"tower": "桥塔", "deck": "桥面", "cables": "悬索"}
        parts.extend(f"{labels.get(name, name)} {value:.1%}" for name,value in score["geometry_coverage"].items())
    return " · ".join(parts)


def replay_player(fast, timed, poster, note):
    return f"""
<section class="box"><div class="switch" aria-label="切换回放">
<button type="button" data-file="fast.webm" aria-pressed="true">不含推理等待 · {fast:.1f} 秒</button>
<button type="button" data-file="timed.webm" aria-pressed="false">保留真实等待 · {timed:.1f} 秒</button>
</div><video id="player" controls playsinline preload="metadata" poster="{esc(poster)}" src="fast.webm"></video>
<p class="muted">{esc(note)}</p>
<div class="links"><a href="fast.webm">直接打开快速版</a><a href="timed.webm">直接打开真实等待版</a></div></section>
<script>const player=document.querySelector('#player'); for(const b of document.querySelectorAll('[data-file]')) b.onclick=()=>{{if(b.getAttribute('aria-pressed')==='true')return;player.pause();player.src=b.dataset.file;for(const x of document.querySelectorAll('[data-file]')) x.setAttribute('aria-pressed',String(x===b));player.load();}};</script>"""


def run_page(folder, result, audit):
    version = result["version"]
    task, baseline = VERSIONS[version]
    title = experiment_title(version, task)
    media = replay_player(audit["fast_seconds"], audit["timed_seconds"], "obs-00.png",
                          "两段视频采用相同的动作画面和播放速度。真实等待版在每次决策时保留当时的观测，并显示从提交观测到收到动作的实测时间。")
    modality = ("模型读取纸面俯视图、目标参考图、关节角和笔尖接触反馈，每轮提交一笔归一化坐标或完成动作。"
                if version in WRITING else "模型读取俯视图、透视图及夹爪编码器反馈，每轮提交一个像素位置和高度目标，或开合夹爪、等待、完成。")
    if version in {"v2.4", "v2.5", "v2.6"}:
        modality = "Astra 读取相机图像与机器人自身反馈，选择下一项动作及其参数。逐轮输入文本包含相机标定和可调用的控制器指令。"
    if version == "v4.2":
        provenance = read(folder / "policy-run.json")
        modality = (f'Astra 读取固定相机 RGB 和两臂自身反馈，通过 '
                    f'xense-robot-skills@{provenance["skill-commit"][:12]} 的技能入口选择机械臂、指尖三维位置、工具姿态和开度。'
                    '下方记录保留每轮动作原文和输入图文。控制器只跟踪当轮目标。'
                    '独立评分要求末秒同一机械臂两指腹持续接触、方块持续离桌且抬升至少 50 mm。'
                    '<a href="../../../implementation.html#inputs">查看实现结果声明与真值核验</a>。')
    if version == "v4.1":
        modality = ("Astra 观察俯视与侧视 RGB、右 TCP 和夹爪开度，在俯视图上选取落点，再逐轮决定闭爪、抬升及结束。"
                    "OpenPI 和 BiFlexivRizon4RT 的动作方法向双臂提交 20 维目标。"
                    "使用真机客户端锁定的 C++ CartesianMotionForceControl，以 1 kHz 仿真时钟执行。"
                    "RDK 接口、关节伺服、夹爪和接触由仿真提供，左臂保持初始姿态。"
                    "通过须抬升至少 50 mm，最后一秒持续达标、两侧指腹接触且离桌，并由模型提交完成。"
                    "真机 TCP、相机标定、夹持力和控制时延待测。")
    if version.startswith("v3."):
        modality = ("Astra 根据相机和腕部反馈读盘、选着、抓放并复核。逐轮提示和原始动作见下表。"
                    if version != "v3.5" else "Astra 对照参考图，依据相机与接触反馈决定用色、笔画和撤笔。")
    rows = []
    usage = result.get("usage") or {}
    for s in read(folder / "steps.json"):
        action = json.dumps(s["action"], ensure_ascii=False, separators=(",", ":")) if s.get("action") else s.get("answer","")
        rejected = f'<br><span class="fail">动作被拒绝 · {esc(s["rejected"])}</span>' if s.get("rejected") else ""
        prompt = f'input-{s["index"]:02d}.txt'
        links = local_link(s["obs"], "观测图") + (" · " + local_link(prompt, "输入文本") if (folder/prompt).is_file() else "")
        rows.append(f'<tr><td>{s["index"]+1}</td><td>{links}</td><td><code>{esc(action)}</code>{rejected}</td><td>{s["decision_seconds"]:.2f} s</td><td>{number(token_total(s.get("usage") or {}))}</td></tr>')
    stop = STOP.get(result.get("stopped"), result.get("stopped","未知"))
    baseline_link = local_link("../../../" + baseline, "同版本基线实验") if baseline else ""
    plate_view = ""
    if (folder / "plate-side.png").is_file():
        plate_view = ('<figure><img src="plate-side.png" width="400" style="max-width:100%;height:auto" '
                      'alt="从盘侧看底层面包、绿色菜叶和顶层面包"><figcaption>盘侧终态特写。按本次动作重放并核对全部已归档物理采样后拍摄，'
                      '供查看层间接触。Astra 实际收到的图像见下方逐步记录。</figcaption></figure>')
    if (folder / "annotation-ink-overlay.png").is_file():
        plate_view = ('<figure><img src="annotation-ink-overlay.png" style="max-width:100%;height:auto" '
                      'alt="固定参考标注与实际接触笔迹"><figcaption>覆盖率采用运行前固定的标注和 2 毫米容差。'
                      '<a href="../../bridge-assets/rubric.json">查阅评分规则</a></figcaption></figure>')
    missing = result.get("missing_usage_receipts", 0)
    receipt_note = f"另有 {missing} 次请求没有返回用量回执，此处仅合计已知用量。" if missing else ""
    metrics = inference_metrics(result["model"], effort(folder, result), usage, result["calls"],
                                audit["measured_wait_seconds"], receipt_note)
    body = f"""<nav class="navtop"><a href="../../index.html#{anchor(version)}">← 全部闭环试次</a>
{baseline_link}</nav><h1>{esc(title)}</h1>
<p>{status(result)} · {esc(stop)} · {esc(folder.name)} · 种子 {esc(result.get("seed","—"))}</p>
{metrics}
{media}<h2>任务评分</h2><p>{esc(verdict_details(result["score"]))}</p><p>{modality} 动作在本地 MuJoCo 仿真中执行。</p>
{plate_view}{evidence_links(folder)}<h2>逐步观测与动作</h2><div class="scroll"><table><thead><tr><th>轮次</th><th>模型输入</th><th>模型输出动作</th><th>实测等待</th><th>本轮 token</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"""
    write(folder / "index.html", page(title+" · "+folder.name, body, f"demo/closed-loop/runs/{folder.name}/index.html"))


def build():
    groups = {v: [] for v in VERSIONS}
    for p in sorted((ROOT / "runs").glob("*/result.json")):
        folder = p.parent
        timing = folder / "timing-audit.json"
        if not timing.exists():
            continue
        r, a = read(p), read(timing)
        if r.get("mode") in FIXED_MODES:
            continue
        run_page(folder, r, a)
        groups[r["version"]].append((folder,r,a))
    simulation_cards, simulation_count = build_reports(CATALOG, ROOT, replay_player)
    sections = []
    for v, (title, baseline) in VERSIONS.items():
        cards = []
        for folder, r, a in groups[v]:
            run_url = "runs/" + quote(folder.name) + "/"
            cards.append(f'<a class="card" href="{run_url}index.html"><img src="{run_url}terminal.png" alt="" loading="lazy">'
                         f'<div><h3>{esc(folder.name)} · {status(r)}</h3><small>决策模型 <strong>{esc(r["model"])}</strong></small>'
                         f'<small>推理强度 {esc(effort(folder, r))} · {r["calls"]} 次决策</small>'
                         f'<small>本次总 token {number(token_total(r.get("usage") or {}))}</small>'
                         f'<small>实测等待 {a["measured_wait_seconds"]:.2f} 秒 · 两种回放 →</small></div></a>')
        entries = '<div class="cards">'+''.join(cards)+'</div>' if cards else '<p class="muted">尚无已归档的双回放试次。</p>'
        diagnostics = simulation_cards.get(v, [])
        if diagnostics:
            entries += (f'<details><summary>历史固定策略对照（{len(diagnostics)} 个）</summary>'
                        '<div class="cards">' + ''.join(diagnostics) + '</div></details>')
        baseline_link = local_link("../" + baseline, "同版本基线实验") if baseline else ""
        sections.append(f'<section class="section" id="{anchor(v)}"><div class="head"><h2>{esc(experiment_title(v, title))}</h2>'
                        f'{baseline_link}</div>{entries}</section>')
    nav_entries = []
    for row in CATALOG:
        trials = groups[row["version"]]
        # The most recently started completed trial is also shown when it failed.
        def startTime(item):
            folder = item[0]
            if "model_archive" in row:
                # Git export rewrites mtimes. Prefer the recorded decision timestamp.
                first = next(iter(read(folder / "steps.json")), {})
                return first.get("request_utc", ""), folder.name
            return (folder / "obs-00.png").stat().st_mtime, folder.name
        latest = max(trials, key=startTime) if trials else None
        live = ("closed-loop/runs/" + quote(latest[0].name) + "/index.html" if latest
                else "closed-loop/index.html#" + anchor(row["version"]))
        nav_entries.append(dict(**row, live=live, display_title=experiment_title(row["version"], row["title"])))
    nav_template = (LAB / "web/version-links.src.js").read_text()
    usage_table = task_usage_table(groups)
    (ROOT.parent / "versions.js").write_text(nav_template.replace(
        "__VERSION_CATALOG__", json.dumps(nav_entries, ensure_ascii=False, indent=2)).replace(
        "__TASK_USAGE_TABLE__", json.dumps(usage_table, ensure_ascii=False)))
    count = sum(len(entries) for entries in groups.values())
    body = f"""<h1>机器人技能试次</h1>
<p>已归档 {count} 个 Astra 闭环试次和 {simulation_count} 个固定策略仿真试次。Astra 闭环每轮由 Astra 读取当前仿真观测并提交一个动作，执行后再观测。打开试次即可切换<strong>不含推理等待</strong>和<strong>保留真实等待</strong>两种回放。</p>
<p class="muted">基线入口保留各版本原有的规划或控制实验。固定策略按物理评分判定。Astra 闭环试次单独记录模型输入、输出、实测决策等待和任务评分；只有评分达标且模型提交完成才计为通过。</p>
<details id="usage"><summary>各任务模型、推理强度和 token 用量</summary>{usage_table}</details>{''.join(sections)}"""
    write(ROOT / "index.html", page("Astra 视觉闭环实验", body, "demo/closed-loop/index.html"))
    print(f"Rendered {count} model trials and {simulation_count} fixed-policy trials across {len(groups)} versions")


if __name__ == "__main__":
    build()
