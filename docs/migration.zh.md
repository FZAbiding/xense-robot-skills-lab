# v1–v3 迁移与恢复记录

源仓库是 FZAbiding/unitree_robotskills，基点 143f01f9a6866248192cc33ce57e58abe35d817d。当时的工作树含 98 个已跟踪文件修改、独立的实验目录及本机环境验证产物。迁移使用副本，原工作区的修改留在原处。

迁移前创建了独立本地 Git bundle，恢复标签为 pre-lab-migration。它包含当时的试次、代码、基线、依赖树中的资源文件和环境搭建记录。虚拟环境、Git 元数据目录和解释器缓存由环境重建。恢复验证核对了 demo 与 artifacts 下 7,499 个文件。bundle 目录内有 RESTORE.txt、bundle.sha256 和完整文件清单。

公开的 Git 历史保存运行器、文档、状态与评分生成器。Release evidence-v1-v3 保存从 32 个试次生成的公开数据包。覆盖 14 项任务，包含失败尝试、逐轮输入、输出、图像、模型用量和计时结果。sha256sum -c manifests/raw-trials.sha256 可在完整本地快照旁校验原始 runs；离线网站构建使用 manifests/recordings.json 校验公开数据。归档记录里的适配器哈希属于试验当时的代码。

重新构建用 README 中的发布命令。以后增加实验时使用新的试次目录、归档版本与发布标签，并将 SHA-256、任务配置和独立评分一并提交。

experiments/records 按试次在 Git 内保存公开的逐轮动作、usage、完整评分、计时核对和已有的运行配置。即使未下载视频，也可独立检查这批决策与结果。构建网站时会同时校验 Git 和 Release 中的核心记录。
