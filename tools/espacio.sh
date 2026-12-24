#!/usr/bin/env bash
# Guardián de espacio (lo usa espacio.yml una vez al día). Solo borra copias viejas de la base de trabajo, y solo si las copias
# pasan de la mitad del límite de GitHub: quedan siempre las 20 más nuevas y el ciclo usa la última. Nunca toca predicciones,
# resultados, modelos ni código: si crece el proyecto, avisa.
set -euo pipefail
R="repos/$GITHUB_REPOSITORY"
limit_mb=${CACHE_LIMIT_MB:-10240} repo_mb=${REPO_LIMIT_MB:-1024}   # copias: límite de GitHub; proyecto: tamaño recomendado
used() { gh api "$R/actions/cache/usage" -q '.active_caches_size_in_bytes / 1048576 | floor'; }
now=$(used); deleted=0
if [ "$now" -ge $((limit_mb / 2)) ]; then
  # sin --paginate en el orden: se ordena aquí para no depender del de la respuesta
  ids=$(gh api --paginate "$R/actions/caches?per_page=100" -q '.actions_caches[] | select(.key | startswith("history-")) | "\(.created_at) \(.id)"' | sort -r | tail -n +21 | cut -d' ' -f2)
  for id in $ids; do gh api -X DELETE "$R/actions/caches/$id" >/dev/null && deleted=$((deleted + 1)); done
fi
repo=$(( $(gh api "$R" -q .size) / 1024 ))
pc=$((100 * now / limit_mb)) pr=$((100 * repo / repo_mb))
echo "copias: $now MB de $limit_mb ($pc %), borradas $deleted | proyecto: $repo MB de $repo_mb ($pr %)"
# aviso los lunes desde el 50 %, y a diario desde el 85 %
top=$(( pc > pr ? pc : pr ))
if [ "$top" -ge 85 ] || { [ "$top" -ge 50 ] && [ "$(date -u +%u)" = 1 ]; }; then
  curl -fsS -H "Title: Stats IA: espacio al $top %" -H "Tags: warning" \
    -d "Copias $pc % (borradas $deleted antiguas), proyecto $pr %. No se ha borrado ninguna prediccion ni resultado." \
    "https://ntfy.sh/$NTFY_PREFIX-changes" >/dev/null || echo "::warning::no se pudo avisar por ntfy"
fi
