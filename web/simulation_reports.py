"""Render archived forward-04 trials into the lab's existing gallery."""
import hashlib
from html import escape
from itertools import groupby
import json
from pathlib import Path
import shutil

from inference_metrics import inference_metrics, number, token_total
from layout import ROOT, experiment_title, page


FIXED_MODES = {"mujoco_fixed_action_baseline", "mujoco_vision_fixed_policy"}


def read(path):
    return json.loads(path.read_text())


def link(href, text):
    return f'<a href="{escape(href, quote=True)}">{escape(text)}</a>'


def checksum_archive(evidence):
    checked = set()
    for line in (evidence / 'media.sha256').read_text().splitlines():
        digest, name = line.split('  ', 1)
        with (evidence / name).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f"Archive checksum mismatch: {evidence / name}")
        checked.add(name)
    return checked


def copy_trial(src, dst, checked, evidence):
    for path in src.iterdir():
        if path.is_file():
            if path.relative_to(evidence).as_posix() not in checked:
                raise ValueError(f"Unpinned trial file: {path}")
            shutil.copy2(path, dst / path.name)
    result = read(dst / 'result.json')
    # The archived v4.0 receipt contains two workstation paths. Display only
    # repository-relative asset paths in the distributable copy.
    for key, field, repo in [('robot_source', 'urdf', 'xense-description'),
                             ('client_source', 'path', 'lerobot-xense')]:
        if key in result:
            path = Path(result[key][field])
            result[key][field] = '/'.join(path.parts[path.parts.index(repo):])
    if 'robot_source' in result:
        (dst / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    return result


PHASES = {'orient': '调整朝向', 'approach': '接近', 'settle': '稳定',
          'close': '执行夹爪目标', 'lift': '抬升', 'hold': '保持'}


def steps_table(steps):
    rows = []
    for phase, group in groupby(steps, key=lambda s: s['phase']):
        segment = list(group)
        last = segment[-1]
        xyz = ', '.join(f'{value:.3f}' for value in last['requested_right_tcp_world_m'])
        rows.append(f'<tr><td>{escape(PHASES.get(phase, phase))}</td>'
                    f'<td>{segment[0]["time_s"]:.2f}–{last["time_s"]:.2f}</td>'
                    f'<td>{len(segment)}</td><td><code>{xyz}</code></td>'
                    f'<td>{last["gripper"]:.2f}</td></tr>')
    return ('<div class="scroll"><table><thead><tr><th>阶段</th><th>指令时间（仿真秒）</th>'
            '<th>指令数</th><th>阶段末右 TCP 目标 xyz（世界系，m）</th>'
            '<th>末帧开度目标 [0,1]</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>')


def write_trial(dst, entry, reg, group, result, replay_player):
    version = entry['version']
    title = experiment_title(version, entry['title'])
    score = result['score']
    is_vision = 'policy_input' in result
    audit = read(dst / 'timing-audit.json')
    steps = read(dst / 'steps.json')
    trajectory = read(dst / 'trajectory.json')
    count = len(steps)
    if (result['version'] != version or count != result['client_action_count'] or len(trajectory) != count
        or audit['model_wait_seconds'] != 0 or any(v['frames'] != count for v in audit['videos'].values())):
        raise ValueError(f"Inconsistent trial receipts in {dst}")
    if (result['mode'] not in FIXED_MODES or result.get('model') is not None
        or result.get('inference_tokens', 0) != 0):
        raise ValueError(f"Unexpected model usage in fixed-policy archive: {dst}")
    usage = dict(input_tokens=0, cached_input_tokens=0, output_tokens=0, reasoning_output_tokens=0)
    metrics = inference_metrics("未调用", "不适用", usage, 0, audit['model_wait_seconds'])
    poster = 'observation.png' if is_vision else 'approach-00.png'
    label = '通过' if score['passed'] else '未通过'
    verdict = f'<span class="status {"pass" if score["passed"] else "fail"}">{label}</span>'
    media = audit['videos']
    player = replay_player(*(media[name]['frames'] / media[name]['fps'] for name in ('fast.webm','timed.webm')),
                           poster, '本试次采用固定策略，两种归档回放均按仿真时间播放，模型等待为 0 秒。')
    overview = '../../../' + entry['baseline']
    anchor = version.replace('.', '-')
    minimum = score['minimum_last_1s_lift_m' if is_vision else 'minimum_final_1s_lift_m']
    bilateral = score['last_1s_both_gel_contacts' if is_vision else 'final_1s_bilateral_contact']
    off_table = score['last_1s_no_table_contact' if is_vision else 'final_1s_no_table_contact']
    evidence_links = [link(file, text) for file, text in [
        ('steps.json', '完整 20 维动作'), ('result.json', '评分 JSON'), ('trajectory.json','物理轨迹与接触'),
        ('timing-audit.json','视频计时核对'), (poster,'首帧 RGB' if is_vision else '接近阶段首帧')]]
    if (dst / 'hold.png').is_file() or (dst / 'hold-39.png').is_file():
        evidence_links.append(link('hold.png' if is_vision else 'hold-39.png','保持阶段末帧'))
    if is_vision:
        target = result['initial_block_xy_for_scenario_only_m']
        grasp_z = next(s['requested_right_tcp_world_m'][2] for s in steps if s['phase'] == 'close')
        setup = (f'场景摆位 xy = ({target[0]:.4f}, {target[1]:.4f}) m · '
                 f'闭爪阶段 TCP 高度目标 {grasp_z*1000:.1f} mm。')
        if 'gel_sliding_friction' in result and 'cube_sliding_friction' in result:
            setup += f' 指腹 / 方块滑动摩擦系数 {result["gel_sliding_friction"]:g} / {result["cube_sliding_friction"]:g}。'
    else:
        setup = '50 mm 红方块，简化桌面，固定抓取初态。'
    evidence_links.append(link(overview.rsplit('/',1)[0] + '/' + reg['config'], '场景与控制参数'))
    key = '视觉定位＋固定动作' if is_vision else '固定动作'
    perception = '控制器从固定初态执行右臂抓取。'
    if is_vision:
        det = result['policy_input']['detection']
        perception = (f'首帧中检测到 {det["red_area_px"]} 个连通红色像素，反投影得到桌面目标 '
                      f'({det["xy_m"][0]:.4f}, {det["xy_m"][1]:.4f}) m。')
    model_link = ""
    if reg.get("model_trials"):
        model_link = link("../" + reg["model_trials"][0] + "/index.html", "查看 Astra-low 指尖抓取试次")
    body = f"""<nav class="navtop">{link('../../index.html#'+anchor, '← 全部试次')} {link(overview,'同版本实验与对照')} {model_link}</nav>
<h1>{escape(title)}</h1><p>{verdict} · {escape(group)} · {escape(dst.name)}</p>
{metrics}
<p>执行策略：{key} · 客户端指令：{count} 条。</p>
{player}<h2>任务评分</h2><p>最大抬升 {1000*score['peak_lift_m']:.1f} mm · 最后 1 秒最低抬升 {minimum*1000:.1f} mm · 双指持续接触{'通过' if bilateral else '未通过'} · 全窗口离桌{'通过' if off_table else '未通过'}。</p>
<p>{setup} {perception} 方块须抬升至少 50 mm，并在最后 1 秒的全部采样点满足高度、双指接触与离桌条件。</p>
<div class="links">{' '.join(evidence_links)}</div><h2>逐步观测与动作</h2>
<p>按执行阶段汇总；逐帧 TCP 与夹爪目标见完整动作记录。</p>{steps_table(steps)}"""
    (dst/'index.html').write_text(page(f'{title} · {dst.name}', body, f'demo/closed-loop/runs/{dst.name}/index.html'))
    prefix = 'runs/' + dst.name + '/'
    card = (f'<a class="card" href="{prefix}index.html"><img src="{prefix}{poster}" loading="lazy" alt="">'
            f'<div><h3>{escape(dst.name)} · {verdict}</h3><small>决策模型 <strong>未调用</strong> · 本次总 token 0</small>'
            f'<small>{escape(group)} · {key}</small>'
            f'<small>{count} 条指令 · 双回放</small></div></a>')
    return card


def model_summary(registry, gallery):
    slugs = registry.get("model_trials", [])
    if not slugs:
        return ""
    rows = []
    for slug in slugs:
        result = read(gallery / "runs" / slug / "result.json")
        score = result["score"]
        passed = score["passed"] and result["stopped"] == "model_finish"
        minimum = score.get("minimum_last_1s_lift_m")
        trial = link("../closed-loop/runs/" + slug + "/index.html", slug)
        cells = [trial, "通过" if passed else "未通过", escape(result["model"]),
                 escape(result["reasoning_effort"]), number(token_total(result["usage"])),
                 str(result["calls"]), f'{result["decision_seconds"]:.2f} 秒',
                 f"{minimum * 1000:.1f} mm" if minimum is not None else "未测得"]
        rows.append("<tr>" + "".join("<td>" + cell + "</td>" for cell in cells) + "</tr>")
    return ('<h2>Astra 闭环抓取</h2><p>右侧 TacCap 指尖抓取桌上的 30 mm 方块。'
            '模型根据双视角观测选择落点、闭爪和抬升。每个摆位保留完整回放、逐轮输入与推理收据。'
            'OpenPI 和 LeRobot 客户端调用锁定版本的 CartesianMotionForceControl；RDK 传输和时钟由 MuJoCo 仿真端提供。'
            '这些试次覆盖中心和两个附近摆位。真机标定、指尖摩擦和实时性能待测。</p>'
            '<div class="scroll"><table><thead><tr><th>试次与双回放</th><th>评分</th><th>决策模型</th>'
            '<th>推理强度（请求设置）</th><th>本次总 token</th><th>实际决策</th><th>实测决策等待</th>'
            '<th>末秒最低抬升</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")


def build_reports(catalog, gallery, replay_player):
    cards, total = {}, 0
    run_ids = set()
    for entry in catalog:
        if 'simulation_archive' not in entry:
            continue
        index = ROOT / entry['simulation_archive']
        reg = read(index)
        version = reg['version']
        if version != entry['version']:
            raise ValueError(f"Version mismatch: {index}")
        evidence = index.parent / 'evidence'
        checked = checksum_archive(evidence)
        overview = gallery.parent / entry['baseline']
        overview.parent.mkdir(parents=True, exist_ok=True)
        resources = [(index, '试次索引'), (index.parent / reg['config'], '场景配置')]
        if reg.get('model_trials'):
            resources.append((index.parent / 'astra-sources.json', '模型试次的控制器版本与工位资产哈希'))
        if (evidence / 'batch.json').is_file():
            resources.extend((path, label) for path, label in [
                (evidence/'batch.json','摆位与摩擦试次'), (evidence/'height-comparison.json','高度对照'),
                (index.parent/'schema_audit.json','客户端字段'), (index.parent/'dataset_audit.json','实际数据维度')])
        else:
            resources.append((evidence/'result.json','纸面笔画离线接口检查'))
        for path, _ in resources:
            shutil.copy2(path, overview.parent / path.name)
        summary, details = [], []
        cards[version] = []
        seen = set()
        for group in reg['groups']:
            passed, trials = 0, []
            for trial in group['trials']:
                src = evidence / trial['evidence']
                dst = gallery/'runs'/trial['id']
                existing = dst / 'result.json'
                if existing.exists() and read(existing).get('mode') not in FIXED_MODES:
                    raise ValueError(f"Trial would overwrite model evidence: {dst}")
                if dst.name in run_ids or src in seen:
                    raise ValueError(f"Duplicate trial: {trial['id']}")
                seen.add(src)
                run_ids.add(dst.name)
                dst.mkdir(exist_ok=True)
                result = copy_trial(src, dst, checked, evidence)
                cards[version].append(write_trial(dst, entry, reg, group['label'], result, replay_player))
                passed += int(result['score']['passed'])
                verdict = '通过' if result['score']['passed'] else '未通过'
                trials.append(link('../closed-loop/runs/'+dst.name+'/index.html', dst.name+' · '+verdict))
            label = escape(group['label'])
            summary.append(f'<tr><td>{label}</td><td>{passed} / {len(trials)}</td></tr>')
            details.append(f'<h3>{label}</h3><div class="links">{" ".join(trials)}</div>')
            total += len(trials)
        if seen != {p.parent for p in evidence.rglob('fast.webm')}:
            raise ValueError(f"Archive/index membership differs: {index}")
        title = experiment_title(version, entry['title'])
        body = (f'<nav class="navtop">{link("../closed-loop/index.html#"+version.replace(".", "-"),"← 全部试次")}</nav>'
                f'<h1>{escape(title)}</h1>{model_summary(reg, gallery)}<h2>固定策略对照</h2><p>固定策略 · 本地 MuJoCo · 证据提交 <code>{escape(reg["evidence_commit"][:12])}</code></p>'
                '<h2>任务评分</h2><div class="scroll"><table><thead><tr><th>试验条件</th><th>物理通过 / 试次</th></tr></thead><tbody>'
                + ''.join(summary) + '</tbody></table></div><h2>试次与回放</h2>' + ''.join(details)
                + '<h2>归档证据</h2><div class="links">' + ' '.join(link(p.name,l) for p,l in resources) + '</div>')
        overview.write_text(page(title,body,'demo/'+entry['baseline']))
    return cards, total
