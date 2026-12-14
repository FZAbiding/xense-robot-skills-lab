"""Present the two archived forward-04 decisions with their original evidence."""
from hashlib import sha256
from html import escape
import json

from layout import page
from inference_metrics import token_total


def trial(demo, slug, arm):
    url = "closed-loop/runs/" + slug
    folder = demo / url
    result = json.loads((folder / "result.json").read_text())
    steps = json.loads((folder / "steps.json").read_text())
    score = result["score"]
    if not (result["version"] == "v4.2" and result["stopped"] == "model_finish"
            and score["passed"] and score["holding-arms"] == [arm]
            and len(steps) == result["calls"] == 5 and not result["missing_usage_receipts"]):
        raise ValueError(f"Unexpected reference trial: {slug}")
    for index, step in enumerate(steps):
        for name, key in [(step["obs"], "image_sha256"), (f"input-{index:02}.txt", "prompt_sha256")]:
            if sha256((folder / name).read_bytes()).hexdigest() != step[key]:
                raise ValueError(f"Input differs from the archived request: {slug}/{name}")
        if (step["tool_calls"] or not step["usage"] or step.get("rejected")
                or step["model"] != "gpt-6.2-astra" or step["reasoning_effort"] != "low"
                or json.loads(step["answer"]) != step["action"]):
            raise ValueError(f"Unexpected decision: {slug}/{index}")
    if sum(token_total(s["usage"]) for s in steps) != token_total(result["usage"]):
        raise ValueError(f"Usage mismatch: {slug}")
    return url, steps, result


def render(demo):
    right, left = [trial(demo, slug, arm) for slug, arm in [
        ("forward04-skill-17-01", "right"), ("forward04-skill-42-01", "left")]]
    total = sum(token_total(t[2]["usage"]) for t in (right, left))
    cards, rows = [], []
    for label, (url, steps, result) in zip(("右臂", "左臂"), (right, left)):
        lift = result["score"]["minimum_last_1s_lift_m"] * 1000
        cards.append(f'''<a class="grasp" href="{url}/index.html">
          <img src="{url}/obs-04.png" width="527" height="1035" alt="{label}指尖持有红色方块的末轮侧视图">
          <span><strong>{label} · 通过</strong> 末秒最低抬升 {lift:.1f} mm</span></a>''')
        rows.append(f'<tr><td><a href="{url}/index.html">{label} · 双回放</a></td><td>{lift:.1f} mm</td>'
                    f'<td>{len(steps)}</td><td>{result["decision_seconds"]:.2f} s</td>'
                    f'<td>{token_total(result["usage"]):,}</td><td><a href="{url}/steps.json">逐轮回执</a></td></tr>')
    summary = f'''<section class="statement" aria-labelledby="statement-title">
      <div><h2 id="statement-title"><a href="implementation.html">实现结果声明</a></h2>
      <p><strong>v4.2 · 两个摆位均通过仿真验证。</strong> Astra 依据双视角 RGB、任务指令和双臂反馈，分别选择右臂和左臂抓起 30 mm 红方块。物体真值仅用于场景与独立评分，真机表现待测。</p>
      <a href="implementation.html#inputs">查看模型输入、动作与真值核验</a></div>
      <div class="captures">{''.join(cards)}</div></section>'''
    url, steps, result = right
    labels = ["接近", "下探", "闭爪", "抬升", "完成"]
    actions = [
        "模型选择右臂，在方块上方设置一个夹爪张开的目标位姿。",
        "模型重新观察后，将指尖目标高度降至 0.765 m，并调整工具朝向。",
        "模型请求闭爪。下一轮反馈的实际开度仍为 0.14926。",
        "模型保持反馈中的 X、Y 和手爪姿态，将指尖目标高度增加 100 mm。",
        "模型看到方块已抬起，提交 finish。物理评分器随后独立判定结果。"]
    buttons, views = [], []
    for i, (label, step, note) in enumerate(zip(labels, steps, actions, strict=True)):
        buttons.append(f'<button type="button" aria-controls="step-{i}" aria-pressed="{str(i == 0).lower()}">{i+1} {label}</button>')
        obs = url + "/" + step["obs"]
        state = []
        for side, name in [("left", "左臂"), ("right", "右臂")]:
            data = step["proprioception"][side]
            xyz = " / ".join(f"{n:.5f}" for n in data["xyz_m"])
            angles = " / ".join(f"{data[k]:.2f}" for k in ("heading_deg", "down_deg", "roll_deg"))
            state.append(f'<tr><th>{name}</th><td>{xyz}</td><td>{angles}</td><td>{data["opening"]:.5f}</td></tr>')
        views.append(f'''<section id="step-{i}" class="decision">
          <a href="{obs}"><img src="{obs}" width="527" height="1035" alt="第 {i+1} 轮模型输入，上方为带标定网格的俯视图，下方为固定侧视图"></a>
          <div><h3>第 {i+1} 轮 · {label}</h3><p>{note}</p>
          <h4>本轮输入的双臂反馈</h4>
          <div class="scroll"><table><thead><tr><th>臂</th><th>指尖中点 X / Y / Z（m）</th><th>方位 / 俯角 / 滚转（°）</th><th>开度</th></tr></thead>
          <tbody>{''.join(state)}</tbody></table></div>
          <p class="muted">开度 1 为全开，0 为请求闭合。数值按显示精度取舍。</p>
          <h4>模型原始回答</h4><pre><code>{escape(step["answer"])}</code></pre>
          <p>等待 {step["decision_seconds"]:.2f} 秒 · {token_total(step["usage"]):,} token · 工具调用 {step["tool_calls"]} 次</p>
          <div class="links"><a href="{obs}">完整观测图</a><a href="{url}/input-{i:02}.txt">原始输入文本</a><a href="{url}/index.html">右臂录像与评分</a></div></div>
          </section>''')
    body = f'''<nav class="navtop"><a href="index.html">机器人技能演示</a><a href="#inputs">逐轮输入与动作</a><a href="#audit">真值核验</a></nav>
    <h1>实现结果声明</h1>
    <p class="muted">Xense forward-04 · v4.2 · MuJoCo 仿真 · 2026 年 12 月 5 日</p>
    <p><strong>Astra 在两个摆位各选一只手，均抓起并保持了 30 mm 红方块。</strong> 两次均为单臂垂直下探，侧视取景不同。这两例验证了从观测、选臂到执行和主动结束的闭环，尚不能估计一般成功率或真机表现。</p>
    <div class="scroll"><table class="results"><thead><tr><th>模型选臂</th><th>末秒最低抬升</th><th>决策次数</th><th>推理等待</th><th>推理 token</th><th>依据</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
    <p class="muted">gpt-6.2-astra · low。10 次决策均有用量回执，合计 {total:,} 个 demo token。两种回放共用同一轮推理记录。</p>
    <h2 id="inputs">模型看到了什么，随后做了什么？</h2>
    <p>右臂试次的每轮请求包含一张俯视与侧视拼图、任务指令、固定标定和两臂当前状态。下方可对照每次观测及紧随其后的回答。</p>
    <div class="switch decisions" hidden>{''.join(buttons)}</div>
    <div aria-live="polite">{''.join(views)}</div>
    <script>
    const selector = document.querySelector('.decisions');
    const buttons = [...selector.querySelectorAll('button')];
    function showDecision(button) {{
      for (const item of buttons) {{
        item.setAttribute('aria-pressed', String(button === item));
        document.getElementById(item.getAttribute('aria-controls')).hidden = button !== item;
      }}
    }}
    for (const item of buttons) item.onclick = () => showDecision(item);
    showDecision(buttons[0]);
    selector.hidden = false;
    </script>
    <h2>视觉、语言与动作怎样连接？</h2>
    <p>这套系统采用 VLA 式闭环。通用多模态模型每次给出一个位姿目标、夹爪开度或完成信号。控制器将目标换算成工具中心点位姿，限速插值并生成 20 维双臂指令。执行后重新取像，模型再做下一次选择。</p>
    <h2 id="audit">是否把仿真特权信息交给了模型？</h2>
    <p><strong>检查两例的运行代码和 10 组图文输入，未发现物体真值参与模型决策或用于修正抓取目标。</strong> 场景、反馈和评分各自使用的数据如下。</p>
    <dl class="boundary">
      <dt>公开条件</dt><dd>目标尺寸 30 mm、要求抬升至少 50 mm、桌高 0.750 m、工作空间和动作格式。俯视网格来自固定相机标定，投影平面为 0.780 m，物体离开该平面时会有视差。</dd>
      <dt>模型输入</dt><dd>两路 RGB 与两臂指尖中点、朝向和开度。仿真用机器人自身状态模拟反馈，未提交物体位姿、目标框、分割掩码、检测器选点、场景种子、触觉图或接触标签。</dd>
      <dt>动作执行</dt><dd>模型自主选臂、位置、姿态、开度和结束时机。运动端校验单次回答并跟踪目标。两例的 10 轮记录均为零工具调用。</dd>
      <dt>独立评分</dt><dd>仿真端记录物体位姿和接触对。模型须提交完成，且最后 1 秒的 21 个采样点都满足同一只手双指腹接触、方块离桌、抬升至少 50 mm。<a href="{url}/trajectory.json">评分轨迹</a>与<a href="{url}/client-actions.json">运动指令</a>分别归档。</dd>
    </dl>
    <h3>关闭评分采样后的离线复核</h3>
    <p>保留物理仿真，禁用评分采样并移除运行器保存的方块初始位置和对象编号引用。重放归档回答后，右臂 208 帧、左臂 206 帧的 20 维动作与反馈均逐帧一致，全部输入文本一致。右臂第 3 轮重渲染有少量像素相差 1 个色阶，启用评分时也观察到同类差异。</p>
    <p>复核只验证执行与评分的数据依赖，未重新请求模型，不计入新增通过数。早期 <a href="v4_1/index.html">v4.1 固定策略对照</a>使用颜色检测和预设动作，与本页模型试次分开统计。</p>
    <h3>适用范围</h3>
    <p>固定网格、已知尺寸和理想化本体反馈降低了定位难度。模型推理时仿真暂停。真实相机误差、标定漂移、等待期间滑落、触觉和双手协同仍需分别验证。</p>'''
    (demo / "implementation.html").write_text(page("实现结果声明", body, "demo/implementation.html", main_class="implementation"))
    return summary
