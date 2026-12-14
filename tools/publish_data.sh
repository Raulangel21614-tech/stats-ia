#!/usr/bin/env bash
# Publica data/out en la rama "data" (un solo commit, sin historial que crezca) y guarda en main el
# registro de predicciones si cambió. Lo usa el ciclo de GitHub Actions.
set -euo pipefail
repo="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
tmp=$(mktemp -d)
cp data/out/*.json "$tmp"/
( cd "$tmp" && git init -q -b data && git add . \
  && git -c user.name="Stats IA" -c user.email="stats-ia@users.noreply.github.com" commit -qm "datos $(date -u +%FT%TZ)" \
  && git push -qf "$repo" data )
rm -rf "$tmp"
if [ -f data/log/predictions.jsonl ] && ! git diff --quiet -- data/log/predictions.jsonl 2>/dev/null || [ -n "$(git ls-files --others --exclude-standard data/log)" ]; then
  git add data/log/predictions.jsonl
  git -c user.name="Stats IA" -c user.email="stats-ia@users.noreply.github.com" commit -qm "registro de predicciones [skip ci]"
  for i in 1 2 3; do git pull -q --rebase origin main && git push -q origin HEAD:main && break || sleep 5; done
fi
