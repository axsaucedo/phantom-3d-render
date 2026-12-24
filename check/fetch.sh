#!/bin/sh
# Fetches the public test files, each pinned to a commit. They have many licences, so they stay in tmp/ and are never committed.
set -eu
cd "$(dirname "$0")/.."
# Worktrees share one copy: set ENGINE_ASSETS to the main checkout's folder.
dir=${ENGINE_ASSETS:-tmp/assets}
mkdir -p "$dir"

get() { # name, repository, commit, paths...
  name=$1 repo=$2 sha=$3; shift 3
  [ "$(cat "$dir/$name/.fetched" 2>/dev/null)" = "$sha" ] && return
  rm -rf "$dir/$name"
  git init -q "$dir/$name"
  git -C "$dir/$name" remote add origin "https://github.com/$repo.git"
  git -C "$dir/$name" sparse-checkout set --no-cone "$@"
  git -C "$dir/$name" fetch -q --depth 1 --filter=blob:none origin "$sha"
  git -C "$dir/$name" checkout -q FETCH_HEAD
  echo "$sha" > "$dir/$name/.fetched"
  echo "fetched $name"
}

get samples KhronosGroup/glTF-Sample-Assets 6927e3f720516e33929f0361d564a2c075f4b3d2 '/Models/model-index.json' '/Models/*/glTF/' '/Models/*/glTF-Binary/' '/Models/*/glTF-Embedded/'
get validator KhronosGroup/glTF-Validator 40a561dad1bfaee4f1adbcb3d0fb0718fdf6b200 '/test/' '/ISSUES.md' '/lib/src/errors.dart'
get generated KhronosGroup/glTF-Asset-Generator 3d99767e9a67fbfe109f0d298c1e8d909bcac9db '/Output/'
