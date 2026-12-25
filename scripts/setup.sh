#!/usr/bin/env bash
# Workbench dependencies and local data. Run from any directory.
set -euo pipefail
cd "$(dirname "$0")/.."
for program in uv git; do
  command -v "$program" >/dev/null || { echo "Install $program before running setup." >&2; exit 1; }
done
upstream="https://github.com/zapier/AutomationBench.git"
revision="6d210543b7a046f0f451c828cd2dadef774276eb"
target="vendor/automationbench"
if [[ ! -e "$target" ]]; then
  mkdir -p vendor
  stage="$(mktemp -d vendor/automationbench.XXXXXX)"
  trap 'rm -rf -- "$stage"' EXIT
  git init -q "$stage"
  git -C "$stage" fetch -q --depth=1 "$upstream" "$revision"
  git -C "$stage" checkout -q --detach FETCH_HEAD
  mv "$stage" "$target"
  trap - EXIT
fi
if [[ ! -d "$target/.git" ]] || [[ "$(git -C "$target" rev-parse HEAD)" != "$revision" ]] || [[ -n "$(git -C "$target" status --porcelain)" ]]; then
  echo "Expected a clean AutomationBench checkout at $revision. Please move $target aside and retry." >&2
  exit 1
fi
uv sync --frozen --python 3.13 --extra test
.venv/bin/python -m cuanything.prepare
if [[ -n "${CUANYTHING_CHROME:-}" ]]; then
  [[ -x "$CUANYTHING_CHROME" ]] || { echo "CUANYTHING_CHROME must name an executable." >&2; exit 1; }
elif [[ "${CUANYTHING_INSTALL_BROWSER:-1}" == 1 ]]; then
  .venv/bin/python -m playwright install --only-shell chromium
fi
echo "Ready. See README.md for the REST demo and tests."
