"use strict";

const demos = [
  { id: "g1d_draw", policy: "GPT6-Astra", model: "G1-D", title: "绘画", video: "draw", duration: "0:34",
    detail: "用合成笔画和测量数据完成记录、编译、导出、模拟执行和归位，共 5 笔。",
    output: "G1-D 绘画工作流生成的 SVG 笔画预览" },
  { id: "g1d_gomoku", policy: "GPT6-Astra", model: "G1-D", title: "五子棋", video: "gomoku", duration: "0:22",
    detail: "用模拟适配器验证自主选点、轮次和松爪确认。相机和夹爪由测试输入替代。" },
  { id: "g1d_chess", policy: "GPT6-Astra", model: "G1-D", title: "中国象棋", video: "chess", duration: "0:34",
    detail: "检查技能包，并用合成棋盘和模拟运行验证识别辅助、计划和执行边界。" },
  { id: "g1d_r1d_navigation", policy: "GPT6-Astra", model: "R1-D", title: "导航", video: "navigation", duration: "0:20",
    detail: "以 home 为输入，生成 1 条符号化航点动作。发送的硬件指令为 0。", readmeOnly: true },
  { id: "r1d_draw", policy: "Fable5.2", model: "R1-D", title: "绘画", video: "draw_r1d", duration: "1:00",
    detail: "用合成输入完成 4 笔绘画和模拟归位，并用仓库附带的 R1-D 模型验证正逆运动学。",
    output: "R1-D 绘画工作流生成的 SVG 笔画预览" },
  { id: "r1d_gomoku", policy: "Fable5.2", model: "R1-D", title: "五子棋", video: "gomuku_r1d", duration: "1:30",
    detail: "当前仓库只提供这段录像。若想体验五子棋选点和轮次流程，可切换到 G1-D 的五子棋演示。",
    footageOnly: true },
  { id: "r1d_chess", policy: "Fable5.2", model: "R1-D", title: "中国象棋", video: "chess_r1d", duration: "0:40",
    detail: "用随仓库提供的模型、样本与模拟 transport 测试棋盘、规则、路径和运行时。" },
  { id: "r1d_sandwich", policy: "Fable5.2", model: "R1-D", title: "三明治", video: "sandwich_r1d", duration: "0:19",
    detail: "用合成夹爪状态在简化场景中完成面包、生菜、面包的堆叠，另外用原 planner 预演一个短路点。",
    output: "简化场景确认三明治堆叠后的俯视图" },
  { id: "r17a_marker_sort", policy: "Fable5.2", model: "R1-7a", title: "马克笔整理", video: "marker_sort", duration: "0:27",
    detail: "载入官方机械臂模型，把正运动学算出的目标交给逆运动学。分色抓取依赖腕部相机、现场标定和关节控制器。" },
  { id: "r17a_bathroom_tidy", policy: "Fable5.2", model: "R1-7a", title: "洗漱台整理", video: "bathroom_tidy", duration: "0:29",
    detail: "运行原仓库的离线检查，覆盖工作流、场景、规划、碰撞与失败后的重试策略。" },
];

const get = (id) => document.getElementById(id);
const video = get("video");
const filters = get("filters");
const queue = get("queue");
const results = window.robotSkillsResults?.skills ?? {};
let active = demos[0];
let model = "全部";

function updateEvidence(demo) {
  const result = results[demo.id];
  const status = get("status");
  status.textContent = demo.footageOnly ? "仅录像" :
    !result ? "等待运行" : result.ok ? result.label : "有检查未通过";
  status.dataset.state = demo.footageOnly || !result ? "partial" : result.ok ? "passed" : "failed";

  get("evidence-text").textContent = result?.ok || demo.footageOnly ? demo.detail :
    "运行日志记录了实际退出状态。安装步骤和复跑命令见中文学习文档。";
  get("test-count").textContent = result?.tests
    ? `测试记录 ${result.tests} 项，跳过 ${result.skipped} 项。` : "";

  get("log").hidden = !result;
  get("log").href = `results/${demo.id}.txt`;
  get("readme").hidden = Boolean(demo.footageOnly);
  get("readme").href = `../skills/${demo.id}/README.zh.md`;
  get("skill").hidden = Boolean(demo.footageOnly || demo.readmeOnly);
  get("skill").href = `../skills/${demo.id}/SKILL.zh.md`;

  const output = get("output");
  const image = get("output-image");
  output.hidden = !result?.image;
  if (result?.image) {
    image.src = `results/${result.image}`;
    image.alt = demo.output;
    get("output-caption").textContent = demo.output;
  } else {
    image.removeAttribute("src");
  }
}

function selectDemo(demo) {
  active = demo;
  const path = `../assets/demo_${demo.video}.mp4`;
  video.pause();
  video.poster = `posters/demo_${demo.video}.jpg`;
  video.src = path;
  video.setAttribute("aria-label", `${demo.model} ${demo.title}录像`);
  get("mp4").href = path;
  get("stage-model").textContent = `${demo.model} · 原仓库录像 · ${demo.policy} · 推理强度和 token 用量未披露`;
  get("stage-title").textContent = demo.title;
  for (const button of queue.querySelectorAll("button")) {
    button.setAttribute("aria-current", String(button.dataset.id === demo.id));
  }
  updateEvidence(demo);
}

function showQueue() {
  queue.replaceChildren();
  const visible = demos.filter((demo) => model === "全部" || demo.model === model);
  for (const demo of visible) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.id = demo.id;
    button.setAttribute("aria-current", String(active.id === demo.id));

    const thumb = new Image(88, 49);
    thumb.src = `posters/demo_${demo.video}.jpg`;
    thumb.alt = "";
    thumb.loading = "lazy";

    const text = document.createElement("span");
    const title = document.createElement("strong");
    const robot = document.createElement("small");
    title.textContent = demo.title;
    robot.textContent = demo.model;
    text.append(title, robot);

    const duration = document.createElement("span");
    duration.className = "duration";
    duration.textContent = demo.duration;
    button.append(thumb, text, duration);
    button.addEventListener("click", () => selectDemo(demo));
    item.append(button);
    queue.append(item);
  }
  if (!visible.includes(active)) {
    selectDemo(visible[0]);
  }
  queue.scrollTop = 0;
}

for (const category of ["全部", "G1-D", "R1-D", "R1-7a"]) {
  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-pressed", String(model === category));
  button.textContent = category;
  button.addEventListener("click", () => {
    model = category;
    for (const filter of filters.querySelectorAll("button")) {
      filter.setAttribute("aria-pressed", String(filter === button));
    }
    showQueue();
  });
  filters.append(button);
}

showQueue();
selectDemo(active);
