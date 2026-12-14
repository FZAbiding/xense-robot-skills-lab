"""Publish v3 policy receipts and physical trial outcomes, including unfinished attempts."""
import html
import json
from pathlib import Path
from urllib.parse import quote

from layout import ROOT, experiment_title, page

HERE = ROOT / "dist/demo/v3"
LOOP = HERE.parent / "closed-loop"
VERSIONS = {r["version"]: r["title"] for r in json.loads((ROOT / "experiments/catalog.json").read_text())
            if r["version"].startswith("v3.")}
FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


def load(path):
    return json.loads(path.read_text())


def collect():
    rows = []
    for config in sorted((LOOP / "runs").glob("*/policy-run.json")):
        folder = config.parent
        setup = load(config)
        if setup["version"] not in VERSIONS:
            continue
        steps = load(folder / "steps.json") if (folder / "steps.json").exists() else []
        receipts = [s["usage"] for s in steps if s.get("usage") is not None]
        usage = {key: sum(u[key] for u in receipts if key in u) for key in FIELDS}
        result = load(folder / "result.json") if (folder / "result.json").exists() else None
        passed = None
        if result:
            for key, value in result.get("usage", {}).items():
                if key in usage and usage[key] != value:
                    raise ValueError(f"{folder.name}: {key} differs between steps and result")
            score = result["score"]
            passed = result["stopped"] == "model_finish" and score.get("success", score.get("passed")) is True
        observations = sorted(folder.glob("obs-*.png"))
        rows.append(dict(version=setup["version"], run=folder.name, seed=setup["seed"],
                         model=setup["model"], reasoning_effort=setup["reasoning_effort"],
                         adapter_sha256=setup["adapter_sha256"], calls=len(steps), missing_receipts=len(steps)-len(receipts),
                         usage=usage, total_tokens=usage["input_tokens"]+usage["output_tokens"],
                         stopped=result["stopped"] if result else None, passed=passed,
                         has_replays=(folder / "timing-audit.json").exists(),
                         latest_observation=observations[-1].name if observations else None))
    return rows


def write(path, text):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text)
    temporary.replace(path)


def publish():
    rows = collect()
    sections = []
    summaries = []
    task_totals = {}
    for version, title in VERSIONS.items():
        trials = [r for r in rows if r["version"] == version]
        cells = []
        for r in trials:
            prefix = "../closed-loop/runs/" + quote(r["run"]) + "/"
            status = ("通过" if r["passed"] else "未通过") if r["passed"] is not None else "尚未归档"
            links = []
            if r["has_replays"]:
                links.append(f'<a href="{prefix}index.html">双视频与评分</a>')
            if r["latest_observation"]:
                links.append(f'<a href="{prefix}{r["latest_observation"]}">最近观测</a>')
            if r["calls"]:
                links.append(f'<a href="{prefix}steps.json">逐轮回执</a>')
            usage = r["usage"]
            amount = f'{r["total_tokens"]:,}' + (f'（{r["missing_receipts"]} 次用量未知）' if r["missing_receipts"] else "")
            cells.append(f'<tr><td>{html.escape(r["run"])}</td><td>{r["seed"]}</td><td>{status}</td>'
                         f'<td>{r["calls"]}</td><td>{usage["input_tokens"]:,}</td><td>{usage["output_tokens"]:,}</td>'
                         f'<td>{amount}</td><td>{" · ".join(links)}</td></tr>')
        confirmed = [r for r in trials if r["passed"] is not None]
        total = sum(r["total_tokens"] for r in trials)
        task_totals[version] = {
            "trials_started": len(trials), "trials_finished": len(confirmed),
            "passed": sum(bool(r["passed"]) for r in confirmed),
            "policy_calls": sum(r["calls"] for r in trials),
            "missing_usage_receipts": sum(r["missing_receipts"] for r in trials),
            "known_usage": {k: sum(r["usage"][k] for r in trials) for k in FIELDS},
            "known_total_tokens": total,
        }
        summaries.append(f'<tr><td><a href="#{version}">{version} · {title}</a></td><td>{len(confirmed)}</td>'
                         f'<td>{sum(bool(r["passed"]) for r in confirmed)}</td><td>{sum(r["calls"] for r in trials)}</td><td>{total:,}</td></tr>')
        detail = ('<div class="scroll"><table><thead><tr><th>试次</th><th>种子</th><th>结果</th><th>决策请求</th>'
                  '<th>输入</th><th>输出</th><th>已知总 token</th><th>证据</th></tr></thead><tbody>'
                  + ''.join(cells) + '</tbody></table></div>') if cells else '<p>尚无在线推理记录。</p>'
        sections.append(f'<section id="{version}"><h2>{version} · {title}</h2>{detail}</section>')
    combined = {key: sum(task[key] for task in task_totals.values()) for key in
                ("trials_started", "trials_finished", "passed", "policy_calls", "missing_usage_receipts", "known_total_tokens")}
    combined["known_usage"] = {k: sum(t["known_usage"][k] for t in task_totals.values()) for k in FIELDS}
    footer = (f'<tfoot><tr><th>全部 v3</th><th>{combined["trials_finished"]}</th>'
              f'<th>{combined["passed"]}</th><th>{combined["policy_calls"]}</th>'
              f'<th>{combined["known_total_tokens"]:,}</th></tr></tfoot>')
    write(HERE / "policy-usage.json", json.dumps({
        "source": "Only turn.completed usage receipts from demo robot-policy inference",
        "total": combined, "tasks": task_totals, "trials": rows,
    }, ensure_ascii=False, indent=2) + "\n")
    title = experiment_title("v3", "G1-D 技能执行记录")
    document = f"<h1>{title}</h1>" + """<p>策略模型 <strong>gpt-6.2-astra</strong>，推理强度 <strong>low</strong>。每个数值都来自 demo 中提交观测、请求动作的模型调用。
输入已含缓存命中，输出已含推理 token。无回执的请求单独标记。失败尝试计入用量，聊天、开发、自检和视频编码均排除。</p><p><a href="policy-usage.json">下载用量明细</a></p>
<div class="scroll"><table><thead><tr><th>任务</th><th>已结束试次</th><th>通过试次</th><th>决策请求</th><th>已知总 token</th></tr></thead><tbody>""" + ''.join(summaries) + '</tbody>' + footer + '</table></div>' + ''.join(sections)
    if any(r["passed"] is None or not r["has_replays"] for r in rows):
        document += """<script data-live>
if (location.protocol.startsWith("http")) {
  const timer = setInterval(async () => {
    if (document.hidden) return;
    try {
      const reply = await fetch(location.pathname, {cache:"no-store"});
      if (!reply.ok) return;
      const fresh = new DOMParser().parseFromString(await reply.text(),"text/html");
      if (fresh.querySelector("main").innerHTML !== document.querySelector("main").innerHTML)
        document.querySelector("main").replaceWith(fresh.querySelector("main"));
      if (!fresh.querySelector("script[data-live]")) clearInterval(timer);
    } catch {}
  }, 10000);
}
</script>"""
    write(HERE / "status.html", page(title, document, "demo/v3/status.html"))


if __name__ == "__main__":
    publish()
