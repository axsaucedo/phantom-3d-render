#!/bin/sh
# Shows every screen of e3d in turn and says what it is, for the owner to judge: check/look.sh E3D ASSETS
set -u
e3d=$1 models=$2/samples/Models data=$2/validator/test/base/data out=tmp/look
truck=$models/CesiumMilkTruck/glTF/CesiumMilkTruck.gltf man=$models/CesiumMan/glTF/CesiumMan.gltf lamp=$models/LightsPunctualLamp/glTF/LightsPunctualLamp.gltf
mkdir -p "$out"

now() { # what comes next, dim as LOOK.md says, and plain where it wants that
  if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-}" != dumb ]; then printf '\n\n  \033[38;2;150;150;150m%s\033[0m\n\n' "$1"; else printf '\n\n  %s\n\n' "$1"; fi
}

now 'the commands'
"$e3d" help
now 'check: a good file, one with warnings, a broken one, and one whose data is missing'
"$e3d" check "$models/Duck/glTF/Duck.gltf" "$models/SheenTestGrid/glTF/SheenTestGrid.gltf" "$data/glb/two_empty_json_chunks.glb" "$data/buffer/not_found.gltf"
now 'tree: every node of a truck, and its animation'
"$e3d" tree "$truck"
now 'at: what is at the middle of the picture'
"$e3d" at "$truck" 320 200
now 'a scene file: its tree and its picture'
sed "s|\.\./tmp/assets|$(cd "$2" && pwd)|" scenes/street.scene > "$out/street.scene"
"$e3d" tree "$out/street.scene"
echo
"$e3d" draw "$out/street.scene" -o "$out/street.png"
now 'draw: three pictures to open'
"$e3d" draw "$truck" -o "$out/truck.png"
"$e3d" draw "$man" -o "$out/walk.png" --play 0 --time 0.6
"$e3d" draw "$lamp" -o "$out/lamp.png"
now 'film: four seconds of a walk, to open in a player'
"$e3d" film "$man" -o "$out/walk.mp4" --play 0 --seconds 4
now 'compare: the truck, and the truck seen from a little further to the side'
"$e3d" draw "$truck" -o "$out/before.png" --eye 4,2.5,6 --look 0,1,0
"$e3d" draw "$truck" -o "$out/after.png" --eye 4.1,2.5,6 --look 0,1,0
echo
"$e3d" compare "$out/before.png" "$out/after.png" -o "$out/difference.png"
now 'an error'
"$e3d" check
if [ -t 0 ] && [ -t 1 ]; then
  now 'view: a walking man, then the scene file. Turn them with the arrow keys, stop time with space, and go on with q'
  sleep 3
  "$e3d" view "$man" --play 0
  "$e3d" view "$out/street.scene"
else
  now 'view needs a terminal, so it is left out here'
fi
