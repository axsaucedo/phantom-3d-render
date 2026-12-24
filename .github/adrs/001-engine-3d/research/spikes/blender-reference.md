# Spike: does Blender tell the truth about glTF geometry?

Run 2026-12-24 with Blender 5.2.2 and its glTF importer 5.2.40. **Gate: passed.** 99 of 100 models agree in hit, distance, direction and node, the one mismatch has a reason, and every planted fault is noticed. Blender is the reference for everything at rest and for animations at their keys. It is not the reference between keys when a rotation turns far, and never for cubic curves between keys.

## How

- `blender-reference/reader.py` reads glTF with numpy alone, written from the specification, and draws position, normal and node for each pixel.
- `check/blender_rays.py` imports the same file in Blender and casts the same rays. It is made to be kept: one start serves many models, and the top of the file explains its input and output.
- `blender-reference/compare.py` holds the limits and runs both. `check/models.json` is the list. Both were committed before the first comparison, in `04065ea`, and have not moved since.

The camera and the axis change are derived. glTF (x, y, z) is Blender (x, -z, y). Both sides build their rays from eye, target, up and angle, each with its own code.

Limits: 256 by 144 rays. A ray is good when hit and node are the same, the distance is within 1e-5 of itself and the flat normals are within 1 degree. A view passes with at most 36 of 36,864 rays off. A model passes when both its views do, from the front and from behind, and something is hit. 28 models are named for a feature and the rest follow the alphabet.

Run from the root of the repository: `ENGINE_ASSETS=... uv run .github/adrs/001-engine-3d/research/spikes/blender-reference/compare.py still`, then `scene`, `poses`, `faults` and `wide`. `proofs.py` beside it runs the same way and shows points 2 and 3 of the list of differences.

## Results

| Comparison | Models | Agreed | Reasons for the rest |
|---|---|---|---|
| At rest, two views | 100 | 99 | `AnimationPointerUVs`: Blender's importer stops with `KeyError: 'animations'` on `KHR_animation_pointer`. Blender is wrong |
| All other fetched models at rest | 247 | 242 | `Compatibility_01` to `_05`: Blender refuses version 2.1 and an unknown extension. No geometry to compare |
| Our culling and tree against `scene.ray_cast`, first surface of either side | 24 | 24 | |
| Animation at keys | 27 models, 114 poses | 114 poses | |
| Between keys, step | 2 models, 12 poses | 12 poses | |
| Between keys, linear, no rotation | 7 models, 30 poses | 30 poses | |
| Between keys, linear, with rotation | 18 models, 60 poses | 26 poses | 34 poses: Blender is wrong. It blends the four numbers in a straight line, the specification asks for slerp. All 34 agree when the reader does the same |
| Between keys, cubic | 3 models, 15 poses | 8 poses | 7 poses: Blender is wrong. Its importer drops the tangents of the file |

At rest, 805,813 rays hit something and 2 of them are off, both by the normal. The distance differs by 6e-8 of itself in the middle case, which is the rounding of single precision. Texture coordinates (within 1e-4) and material agree on every good ray, though they do not decide.

Proof for the cubic curves: `animation_utils.py` and `animation_node.py` of the importer keep only the middle value of each key and let Blender choose the handles. With all tangents of `Animation_Node_04` set to zero, Blender's answers stay the same to the bit, while the formula's change.

The groups between keys share models but no poses. No fetched model has a cubic curve on shape weights, so that case is not tried.

## Planted faults

Number of models that notice, out of those that agree without the fault.

| Fault | At rest, of 99 | At keys, of 27 | Models to keep for it |
|---|---|---|---|
| Half a pixel | 99 | 27 | any |
| Angle of the camera 1% wrong | 99 | 27 | any |
| Rotation turned the other way | 31 | 11 | `CesiumMilkTruck`, `Fox` |
| Parent lost | 22 | 12 | `CesiumMilkTruck`, `NegativeScaleTest`, `VirtualCity` |
| Bone weights ignored | 3 | 9 | `Animation_Skin_04`, `Animation_Skin_08`, `RecursiveSkeletons`; `CesiumMan` and `Fox` only when animated |
| Hidden faces drawn | 33 | 1 | `Instancing_07`, `AttenuationTest`, `TextureSettingsTest` |
| Mirror does not turn the front round | 4 | 0 | `NegativeScaleTest`, `Node_NegativeScale_01`, `Node_NegativeScale_12`, `Instancing_07` |
| Shapes ignored | 1 | 3 | `MorphPrimitivesTest` at rest; `AnimatedMorphCube`, `SimpleMorph`, `MorphStressTest` animated |
| Sparse data ignored | 3 | 0 | `SimpleSparseAccessor`, `Accessor_Sparse_02`, `Accessor_Sparse_03` |
| Strips wound one way only | 3 | 0 | `MeshPrimitiveModes`, `Mesh_PrimitiveMode_04`, `Mesh_PrimitiveMode_11` |

Most models say nothing about mirrors, bones, shapes, sparse data and strips. A check that leaves the few named here out does not test them.

## Where Blender differs from the specification

1. Rotations between linear keys are blended in a straight line and not by slerp.
2. Tangents of cubic curves are dropped.
3. A mirrored root joint does not turn the front of a skinned mesh round (section 3.7.4). Four made-up files show it: with the mirror above the joints Blender is right, with it on the root joint, named as skeleton or not, Blender draws the back. No fetched model has this.
4. A mesh with vertex colours and no material gets a double-sided material, while the default is single sided. The tool corrects this by the rule of the specification.
5. `KHR_animation_pointer` on the texture of a material extension stops the import.
6. A file of version 2.1 is refused.

## Where the reader was wrong

The comparison found three mistakes on our side, and none of them moved a limit. The camera's axes are left-handed, so the test for the front had the wrong sign (9 of 100 agreed before the fix). Rotations were used at the length the file gives them, 1.002 for some stored in bytes and 0.99985 in `TextureEncodingTest`; Blender makes them unit, and so should the engine. The winding of skinned meshes ignored the skeleton; that came from reading the specification, since no model shows it.

## For the checks of the project

- Take `check/blender_rays.py` as it is. 200 jobs over 100 models take 34 s at best with a load of about 110 to 160 on this machine, start included. Leave out `NodePerformanceTest`: its 10,000 nodes take over 5 minutes to import.
- Compare animations with Blender at keys. Between keys use the formulas in `reader.py` as the published specification, or Godot if it proves right there.
- The normal is that of the flat triangle on its front side. An engine that turns it towards the viewer on double-sided surfaces has to turn it back first.
- `KHR_node_visibility`, `EXT_mesh_gpu_instancing` and compressed meshes were left out, since the reader does not know them.
- The checks need the mirrored root joint as a file of their own, with the specification as the source.
