#!/usr/bin/env bash
# Expose every skill in .agents/skills (the canonical copy, read natively by Codex)
# to Claude Code (.claude/skills) and OpenCode (.opencode/skills) via relative
# per-skill symlinks. Safe to re-run: adds links for new skills, removes links
# whose target skill was deleted, and never touches real (non-symlink) folders.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
canonical_dir="$repo_root/.agents/skills"
harness_dirs=(".claude/skills" ".opencode/skills")

for harness_dir in "${harness_dirs[@]}"; do
  target_dir="$repo_root/$harness_dir"
  mkdir -p "$target_dir"

  # Drop dangling symlinks left behind by removed skills.
  for link in "$target_dir"/*; do
    if [ -L "$link" ] && [ ! -e "$link" ]; then
      rm "$link"
      echo "removed stale $harness_dir/$(basename "$link")"
    fi
  done

  for skill_path in "$canonical_dir"/*/; do
    skill_name="$(basename "$skill_path")"
    [ -f "$skill_path/SKILL.md" ] || continue
    link_path="$target_dir/$skill_name"
    if [ -e "$link_path" ] && [ ! -L "$link_path" ]; then
      echo "skipped $harness_dir/$skill_name (real folder exists, not overwriting)"
      continue
    fi
    ln -sfn "../../.agents/skills/$skill_name" "$link_path"
  done

  echo "$harness_dir: $(find "$target_dir" -mindepth 1 -maxdepth 1 -type l | wc -l | tr -d ' ') skills linked"
done
