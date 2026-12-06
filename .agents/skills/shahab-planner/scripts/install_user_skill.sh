#!/usr/bin/env bash
set -euo pipefail

source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
skill_name="$(basename -- "$source_dir")"
: "${HOME:?HOME must be set to install the user-scoped Skill}"

if [[ "$skill_name" != "shahab-planner" || ! -f "$source_dir/SKILL.md" ]]; then
  printf 'Error: run this installer from the shahab-planner repository Skill.\n' >&2
  exit 2
fi

skill_parent="$HOME/.agents/skills"
target_dir="$skill_parent/$skill_name"

if [[ -e "$target_dir" || -L "$target_dir" ]]; then
  if [[ -d "$target_dir" ]] && diff -qr -- "$source_dir" "$target_dir" >/dev/null; then
    printf 'Skill already installed and matches this checkout: %s\n' "$target_dir"
    exit 0
  fi
  printf 'Error: refusing to replace an existing, different Skill installation: %s\n' "$target_dir" >&2
  printf 'Move or remove that path explicitly, then run this installer again.\n' >&2
  exit 1
fi

mkdir -p -- "$skill_parent"
stage_dir="$(mktemp -d "$skill_parent/.${skill_name}.install.XXXXXX")"
cleanup() { rm -rf -- "$stage_dir"; }
trap cleanup EXIT
cp -R -- "$source_dir/." "$stage_dir/"
mv -- "$stage_dir" "$target_dir"
trap - EXIT
printf 'Installed user-scoped Skill: %s\n' "$target_dir"
