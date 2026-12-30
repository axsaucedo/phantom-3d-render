#!/bin/sh
# Fetches the public test files, each pinned to a commit. They have many licences, so they stay in tmp/ and are never committed.
set -eu
root=$(dirname "$0")/..
# Worktrees share one copy: set ENGINE_ASSETS to the main checkout's folder.
dir=${ENGINE_ASSETS:-$root/tmp/assets}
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

# The validator itself, for the live comparison. It is unpacked and never installed.
live=$root/tmp/gltf-validator
if [ ! -f "$live/package/index.js" ]; then
  mkdir -p "$live"
  pack=$live/gltf-validator-2.0.0-dev.3.10.tgz
  [ -f "$pack" ] || npm pack --silent --pack-destination "$live" gltf-validator@2.0.0-dev.3.10
  echo "4e03dbdc3bc0d1342afd5d2d7ae341a7e3474502ccb872b02dbbaddaee0fdec6  $pack" | shasum -a 256 -c -
  tar -xzf "$pack" -C "$live"
fi
# holdout/ looks for it in a folder of its own, and would fetch it there without a check of its hash.
if [ ! -e "$root/tmp/validator/package" ]; then
  mkdir -p "$root/tmp/validator"
  cp -R "$live/package" "$root/tmp/validator/package"
fi

get samples KhronosGroup/glTF-Sample-Assets 6927e3f720516e33929f0361d564a2c075f4b3d2 '/Models/model-index.json' '/Models/*/glTF/' '/Models/*/glTF-Binary/' '/Models/*/glTF-Embedded/'
get validator KhronosGroup/glTF-Validator 40a561dad1bfaee4f1adbcb3d0fb0718fdf6b200 '/test/' '/ISSUES.md' '/lib/src/errors.dart'
get generated KhronosGroup/glTF-Asset-Generator 3d99767e9a67fbfe109f0d298c1e8d909bcac9db '/Output/'
