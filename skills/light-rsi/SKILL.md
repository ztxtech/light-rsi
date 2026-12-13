---
name: light-rsi
license: MIT
description: Set up, run, or update Light RSI in a project. Use for goal-driven coding with measurable acceptance checks, independent review in a fresh session, and progress reports. 支持初始化、独立验收和进度查询。
---

# Light RSI

Light RSI 以全局 Agent Skill 分发；每个项目的 `.light-rsi/` 单独初始化和更新。全局 Skill 更新不会自动改变任何项目文件。

## 选择操作

- 用户要全局安装或更新 Skill：提供或执行下方 Skills CLI 命令，并说明它只改全局 Skill。
- 用户要在项目里启用 Light RSI：对明确选定的项目执行 `init`。
- 用户要更新项目内协议：使用当前已安装的 Skill 对目标项目执行 `update`。仅预览时加 `--dry-run`。
- 用户要运行 RSI：确认宿主支持独立会话、命令执行和联网检索。缺少能力时明确标记受阻的验收项。先读项目的 `.light-rsi/goal.md`、`.light-rsi/AGENTS.md` 和两份 memory，再按协议执行。
- 用户在 RSI 正在运行时从侧边对话询问进度：先按本文件的四行格式汇报，再继续当前任务。

不要把全局 Skill 更新说成项目文件更新。除非用户请求项目初始化/更新，或当前任务明确包含该操作，否则不要写入项目文件。

## 全局安装与更新

为 Codex 全局安装：

```sh
npx skills add ztxtech/light-rsi --skill light-rsi -g -a codex
```

更新全局 Skill：

```sh
npx skills update light-rsi -g
```

Skills CLI 只更新已安装的 Skill。它不会同步任何项目的 `.light-rsi/`。
Skills CLI 1.10.1 需要 Node.js 22.20 或更新版本；项目助手需要 Python 3.8 或更新版本。

## 初始化项目

1. 从当前工作区确定宿主项目根目录。有多个项目时使用用户指定的路径。
2. 调用本 Skill 内的项目助手，并显式传入项目路径：

   ```sh
   python3 <skill-root>/scripts/manage_project.py init --project <project-root>
   ```

   `<skill-root>` 是本文件所在目录。助手只依赖 Python 3 标准库，安装 Skill 后可离线运行。
3. 按命令结果报告创建的文件。初始化会创建 `.light-rsi/`、由模板生成的 goal 和 RSI memory、只忽略运行时文件的 `.light-rsi/.gitignore`、受管文件哈希清单，以及宿主 `AGENTS.md` 中带标记的指令块。
4. 若用户已给出明确目标和可检查的完成条件，将其写入 `.light-rsi/goal.md`；否则保留模板供用户填写。

助手只写入所选项目，优先在 `/tmp` 暂存，跨卷时在目标卷暂存以便原子替换。不会接管项目的计划、状态、trace、日志、代码、数据、结果或领域 memory。

已有受管项目再次执行 `init`，仅从项目模板补齐缺失的运行文件。发现旧 Git clone 时，报告旧更新方式 `git -C .light-rsi pull --ff-only`，并提醒先备份 runtime 文件与本地改动。发现无法识别的目录时，保持原样并要求人工检查；不自动删除、迁移或接管。

## 更新项目文件

全局 Skill 更新后，在目标项目执行：

```sh
python3 <skill-root>/scripts/manage_project.py update --project <project-root>
```

助手按清单比较上次基线：仅更新未改过的受管文件，保留 goal、memory 和额外文件，只替换宿主 `AGENTS.md` 中的标记块，并维护 Skill 源版本与项目文件内容的哈希。如果发现本地改动或标记格式错误，整轮停止且不写任何文件，并列出冲突。

逐项检查冲突，对照 Skill 当前文件与项目文件完成合并后，才可明确登记已复核：

```sh
python3 <skill-root>/scripts/manage_project.py update --project <project-root> --accept-current
```

只有在冲突已检查并合并后使用 `--accept-current`。该参数一次登记所有已复核的本地差异，同时更新其他未改动的受管文件。用户要求预览时只使用 `--dry-run`。

## RSI 进度汇报

RSI 正在执行时，用户从侧边对话询问进度，先依据当前运行记录和已核实结果，用以下四行简短回答，再继续当前任务：

```text
- 轮次/测试：已完成 X 轮；已运行 X 项测试（通过 X、失败 X、未运行 X）。
- 每轮发现：第 1 轮……；第 2 轮……。
- 当前最好结果：指标、分母、评估范围和来源；未测结果写“未测”。
- 下一道门槛：下一项操作；通过条件……。
```

不估算缺失数字，不把诊断样本说成完整评估；假设和未测修复明确标注为“未验证”。回答后继续原任务，除非用户要求转向。
