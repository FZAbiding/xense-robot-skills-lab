"""Common per-trial inference metrics for model and fixed-policy reports."""
from html import escape

USAGE_NOTE = "总 token 为输入加输出。缓存命中已计入输入，推理 token 已计入输出。统计仅取 demo 推理请求返回的 usage；聊天、开发和仿真计算不计入。"


def token_total(usage):
    if "input_tokens" in usage and "output_tokens" in usage:
        return usage["input_tokens"] + usage["output_tokens"]


def number(value):
    return f"{value:,}" if value is not None else "未记录"


def inference_metrics(model, reasoning_effort, usage, calls, wait_seconds, receipt_note=""):
    return f"""<div class="metrics"><div><small>决策模型</small><strong>{escape(model)}</strong></div>
<div><small>推理强度（请求设置）</small><strong>{escape(reasoning_effort)}</strong></div>
<div><small>本次总 token</small><strong>{number(token_total(usage))}</strong></div>
<div><small>实际决策</small><strong>{calls} 次</strong></div><div><small>实测决策等待</small><strong>{wait_seconds:.2f} 秒</strong></div></div>
<p>输入 {number(usage.get("input_tokens"))}（其中缓存命中 {number(usage.get("cached_input_tokens"))}） · 输出 {number(usage.get("output_tokens"))}（其中推理 {number(usage.get("reasoning_output_tokens"))}）。{USAGE_NOTE}{escape(receipt_note)}</p>"""
