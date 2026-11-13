#!/usr/bin/env bash
# Поиск похожих решений перед стартом задачи.
# Использование: search.sh "слово1|слово2" [доп. папки...]
# Ищет (без учёта регистра, regex ripgrep/grep -E) по:
#   - журналам и каталогу инструментов claude-tools;
#   - docs/ и CLAUDE.md проектов-соседей (папки рядом с claude-tools);
#   - истории сессий Claude Code (~/.claude/projects/*.jsonl) — только имена файлов и число совпадений.
set -u
q="${1:?usage: search.sh \"pattern\" [dirs...]}"; shift || true
root="$(cd "$(dirname "$0")/../.." && pwd)"
parent="$(dirname "$root")"
if command -v rg >/dev/null; then g=(rg -i -n --no-heading -m 5); gl=(rg -i -c); else g=(grep -rniE -m 5); gl=(grep -rciE); fi

echo "== claude-tools: журналы, инструменты, шаблоны =="
"${g[@]}" -e "$q" "$root/journals" "$root/tools/INDEX.md" "$root/templates" 2>/dev/null

echo; echo "== проекты рядом ($parent) =="
for p in "$parent"/*/; do
  [ "$p" = "$root/" ] && continue
  for t in "$p/docs" "$p/CLAUDE.md" "$p/AGENTS.md"; do
    [ -e "$t" ] && "${g[@]}" -e "$q" "$t" 2>/dev/null
  done
done | head -200

for d in "$@"; do echo; echo "== $d =="; "${g[@]}" -e "$q" "$d" 2>/dev/null | head -100; done

if [ -d "$HOME/.claude/projects" ]; then
  echo; echo "== история сессий (файл:совпадений) =="
  "${gl[@]}" -e "$q" "$HOME/.claude/projects" 2>/dev/null | grep -v ':0$' | sort -t: -k2 -nr | head -15
fi
