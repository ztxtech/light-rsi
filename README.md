# Light RSI

[简体中文](README_zh-CN.md) · [Explore the loop](https://ztxtech.github.io/light-rsi/) · [Install](#install) · [Try it in a temporary project](#try-it)

**Give a second agent the tests, the files, and the goal. Keep the first agent’s explanation out of the review.**

Light RSI is an Agent Skill for coding tasks that take more than one attempt. It keeps acceptance criteria in your repo and asks a fresh reviewer to reproduce the result. If a check fails, the next round starts with that failure.

Suppose an agent fixes duplicate CSV imports. One successful import tells you very little. Try giving it this task instead.

```text
$light-rsi Initialize this project and fix duplicate order imports.
Import a CSV with two distinct orders twice into an empty test database.
After each import, check that exactly two rows exist and that both IDs
and amounts match. Run the existing tests. Use a disposable database only.
Have a fresh reviewer return the commands and both query results.
```

The [reviewer](agents/evaluator.md) gets the goal, raw artifacts, and acceptance checks. The host needs separate agent sessions for blind review, command execution for tests, and web access for research. The bundled Python helper handles setup and updates offline.

## Install

With Git and Node.js 22.20+ installed, add the Skill globally for Codex.

```sh
npx skills add ztxtech/light-rsi --skill light-rsi -g -a codex
```

Open the target project and ask `$light-rsi Initialize this project`. The helper uses Python 3.8+ on macOS or Linux. It creates `.light-rsi/` and appends a marked block to `AGENTS.md`. Fill in the goal and measurable checks in `.light-rsi/goal.md`, then ask `$light-rsi Complete the goal in .light-rsi/goal.md`.

## Try it

Run this in Bash or Zsh with Git and Python 3. It creates a disposable project and edits a local review prompt. The update preview should flag `agents/evaluator.md` and leave `my local edit` on the last line.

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

## Updates and existing projects

- **Global Skill.** Run `npx skills update light-rsi -g` to refresh the installed bundle.
- **One project.** Ask `$light-rsi Preview updates to this project's Light RSI files`. Review the plan and ask it to apply the update. A conflict stops the entire plan before any changes are written.
- **Local edits.** Merge every conflict before using `update --accept-current`. This accepts all reviewed differences and still upgrades untouched files. A reviewed edit survives repeat updates. When its source changes, review the merge again.
- **Fresh clone.** Commit the protocol, templates, manifest, and host pointer together. Run `init` again to recreate missing, Git-ignored runtime files from the project's templates.
- **Manual Git install.** Back up your goal, memory, and custom prompts. Check the remote before running `git -C .light-rsi pull --ff-only`. Migration is manual.

## How the loop works

```
goal → diagnose → independent diagnosis → gated brainstorm
     → external evidence → implement → independent evaluation → iterate → close
```

Specialist prompts cover outside research, blank-context evaluation, and periodic fact review. Before decomposition, a gate decides whether independent agents are worth their cost. High-impact factual documents are checked against dated evidence and history; only the main agent writes the host project's append-only review ledger.

Everything else stays outside. Plans, state, logs, traces, code, data, and results belong to the host project and are never managed here.

| Inside `.light-rsi/` | Outside `.light-rsi/` |
| --- | --- |
| `goal.md`: objective and done criteria | The host project's plans and state files |
| `memory/positive.md`, `memory/negative.md`: what the loop learned about itself | Logs, traces, run artifacts |
| `AGENTS.md`: the loop protocol | Code, data, results |
| `agents/`: the specialist prompts | Project-level memory and domain knowledge |
| `.gitignore` and `.light-rsi-manifest.json`: runtime exclusions and update baseline | Plans and state files |

Memory is RSI-scoped on purpose: it records which loop rules, checks, and search moves worked or failed, never project knowledge. Entries carry a status, evidence, limits, and a compatibility judgment (`exact`, `partial`, `none`, `unknown`). Only `exact` matches may be reused as a prior; `partial` or `unknown` matches must pass the cheapest adaptation test first; `none` is contrast only, and the loop retries instead of forcing an old answer onto a new problem.

## Verify the distribution

```sh
python3 scripts/build_skill.py --check
bash tests/project_sync.sh
gh skill publish --dry-run
```

Run `python3 scripts/build_skill.py` after editing canonical files. The checks compare the installed resources with their sources, exercise the helper in a disposable project, and validate the Skill metadata with GitHub CLI.

## Structure

| Path | Role |
| --- | --- |
| `skills/light-rsi/SKILL.md` | Globally installable Agent Skill and project workflow |
| `skills/light-rsi/` | Self-contained installed Skill bundle: protocol, agent prompts, templates, and helper |
| `scripts/build_skill.py` | Syncs canonical repository sources into the Skill bundle |
| `scripts/manage_project.py` | Canonical offline project initializer and guarded updater |
| `assets/project.gitignore` | Runtime-only ignore rules copied into the Skill bundle |
| `AGENTS.md` | Loop protocol: scope, hard rules, development discipline, goal, memory, gated parallel dispatch, nine-step loop, stop conditions |
| `agents/web-research.md` | External-evidence agent: answer-first, BFS, decomposition, DFS, failure questions, trends |
| `agents/evaluator.md` | Blank-context diagnosis and evaluation agent |
| `agents/document-reviewer.md` | Read-only reviewer for factual project documents |
| `goal.template.md` | Goal schema, copied to `goal.md` on first run |
| `memory/*.template.md` | Memory schema, copied to `memory/*.md` on first run |
| `docs/` | Project page |

## Origins

Light RSI adapts the goal and review loop from [AION](https://github.com/ztxtech/aion), a time-series research project. The [protocol](AGENTS.md) defines the nine stages of recursive self-improvement and the conditions for stopping.

[Report a reproducible problem](https://github.com/ztxtech/light-rsi/issues/new) with the command, expected result, and actual output. Remove private project details first.

## License

[MIT](LICENSE) © 2026 ztxtech
