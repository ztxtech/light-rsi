# Light RSI

[English](README.md) · [交互演示](https://ztxtech.github.io/light-rsi/) · [查看评估指令](agents/evaluator.md)

**让另一个智能体从头验收代码。** 你把任务和验收条件写进项目，负责实现的智能体修改代码，另一个智能体在新会话里拿到目标、文件和复现命令，自己跑一遍。它看不到实现者的解释。

比如，你让智能体修复 CSV 导入时重复写入的问题。它跑了一次导入，看到数据库里有两行，就报告完成。再导入一次，数据库里可能已经有四行了。

把下面这段交给智能体，就能把这个问题写进验收条件。

```text
用 Light RSI 修复订单重复导入。用两笔不同订单生成一份 CSV，
在空的测试库中连续导入两次。每次导入后都要恰好有两行，
逐项核对订单号和金额，并运行原有测试。只允许使用临时测试库。
请独立验收并给出复现命令和两次查询结果。
```

这是一个示例任务。实际运行需要宿主支持独立会话、命令执行和联网检索。遇到权限或环境限制时，请让智能体明确标出未验证的条件。

## 在项目里使用

安装需要 Git 和 Node.js 22.20+。项目助手在 macOS 或 Linux 上使用 Python 3.8+ 标准库。

```sh
npx skills add ztxtech/light-rsi --skill light-rsi -g -a codex
```

打开目标项目，输入 `$light-rsi 初始化本项目`。检查生成的 `.light-rsi/goal.md`，填好目标和可复现的验收条件，再输入 `$light-rsi 完成 .light-rsi/goal.md 中的目标`。也可以把初始化和具体任务放在同一条消息里。

想先试试文件更新，可以运行下面的命令。它只在临时目录里改动提示词，并演示遇到本地修改时如何停止更新。最后应看到 `agents/evaluator.md` 和 `my local edit`。

```sh
(
  set -eu
  demo=$(mktemp -d)
  trap 'rm -rf "$demo"' EXIT
  git clone -q --depth 1 https://github.com/ztxtech/light-rsi.git "$demo/src"
  mkdir "$demo/project"
  helper="$demo/src/skills/light-rsi/scripts/manage_project.py"
  python3 "$helper" init --project "$demo/project"
  prompt="$demo/project/.light-rsi/agents/evaluator.md"
  echo 'my local edit' >> "$prompt"
  update_rc=0
  python3 "$helper" update --project "$demo/project" --dry-run || update_rc=$?
  test "$update_rc" = 2
  grep -qx 'my local edit' "$prompt"
  tail -n 1 "$prompt"
)
```

## 更新和迁移

先运行 `npx skills update light-rsi -g` 更新全局技能。再在要升级的项目里输入 `$light-rsi 预览本项目的更新`，查看差异后让它执行更新。

- 可以把协议、模板、清单和宿主 `AGENTS.md` 一起提交到 Git。目标和两份记忆由 `.light-rsi/.gitignore` 排除。新克隆的项目再次初始化时会从项目模板补齐缺失的运行文件。
- 项目更新遇到本地修改时会列出冲突。逐项合并后再使用 `update --accept-current`。这个选项一次接受所有可登记的差异，其他未修改的文件仍会正常升级。
- 旧版手动克隆请先备份目标、记忆和自定义提示词。核对远端后可继续使用 `git -C .light-rsi pull --ff-only`。

遇到问题时，请附上复现命令、预期结果和实际输出，隐去项目私有信息。[提交问题](https://github.com/ztxtech/light-rsi/issues/new)

## 许可证

[MIT](LICENSE) © 2026 ztxtech
