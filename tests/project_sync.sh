#!/usr/bin/env bash
# 仅在临时副本中模拟升级。运行真实分发入口，避免只测到规范源。
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d /tmp/light-rsi-check.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
cp -R skills/light-rsi "$work/skill"
helper="$work/skill/scripts/manage_project.py"
host="$work/test project"
local_dir="$host/.light-rsi"
mkdir "$host"
echo 'Local rules' > "$host/AGENTS.md"

run_helper() {
  python3 "$helper" "$@" --project "$host"
}

expect_conflict() {
  local status=0
  run_helper "$@" > "$work/result" 2>&1 || status=$?
  if [[ $status -ne 2 ]]; then
    cat "$work/result"
    exit 1
  fi
}

run_helper init --dry-run
test ! -e "$local_dir"
run_helper init
cmp LICENSE "$local_dir/LICENSE"
cp -R "$host" "$work/initial"
run_helper init
run_helper update
diff -r "$work/initial" "$host"
grep -qx 'Local rules' "$host/AGENTS.md"

# 新克隆只有模板。补齐三个运行文件后，后续命令必须保留用户内容。
rm "$local_dir/goal.md" "$local_dir/memory/positive.md" "$local_dir/memory/negative.md"
run_helper init
diff -r "$work/initial" "$host"
echo 'My goal' > "$local_dir/goal.md"
echo 'My notes' > "$local_dir/memory/positive.md"
echo 'Extra' > "$local_dir/extra.md"
echo 'Reviewed merge' > "$local_dir/agents/evaluator.md"
echo 'New version' >> "$work/skill/AGENTS.md"
cp -R "$host" "$work/edited"
expect_conflict update
grep -q 'agents/evaluator.md' "$work/result"
diff -r "$work/edited" "$host"
run_helper update --accept-current
run_helper update
cmp "$local_dir/AGENTS.md" "$work/skill/AGENTS.md"
grep -qx 'Reviewed merge' "$local_dir/agents/evaluator.md"
grep -qx 'My goal' "$local_dir/goal.md"
grep -qx 'My notes' "$local_dir/memory/positive.md"
grep -qx 'Extra' "$local_dir/extra.md"
echo 'Changed upstream' >> "$work/skill/agents/evaluator.md"
expect_conflict update
grep -qx 'Reviewed merge' "$local_dir/agents/evaluator.md"

echo '<!-- light-rsi:end -->' >> "$host/AGENTS.md"
expect_conflict update --accept-current
cp "$work/initial/AGENTS.md" "$host/AGENTS.md"
mv "$local_dir/agents" "$work/outside"
ln -s "$work/outside" "$local_dir/agents"
expect_conflict update --accept-current
grep -qx 'Reviewed merge' "$work/outside/evaluator.md"
echo '{}' > "$local_dir/.light-rsi-manifest.json"
expect_conflict init
expect_conflict update

host="$work/legacy"
git init -q "$host/.light-rsi"
git -C "$host/.light-rsi" remote add origin https://example.invalid/private-location
for action in init update; do
  expect_conflict "$action"
  grep -q 'pull --ff-only' "$work/result"
  if grep -q 'private-location' "$work/result"; then exit 1; fi
done
test ! -e "$host/AGENTS.md"
echo 'Project sync checks passed.'
