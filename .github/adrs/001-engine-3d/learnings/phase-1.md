# Learnings: phase 1, loading

- 2026-12-24: The validator does not compare `min` and `max` of an accessor that has neither a buffer view nor sparse values. Its data has 17 good files that declare bounds their zeros do not reach.
- 2026-12-24: The validator reads an empty JSON chunk, and reports bad JSON, only when another chunk follows it. An empty one at the end gives one error, not two.
- 2026-12-24: The declared `min` and `max` of the sample models are a free check of reading accessors: they hold in all 316 files.
- 2026-12-24: IridescenceSuzanne requires its extension only as GLB. Its glTF form opens, so the 12 refused models are counted by their glTF form.
- 2026-12-24: The reader of the Blender spike ignores the padding between the columns of small matrices. Of 96,518 accessors only the three in `get_elements_matrix.gltf` differ from ours because of it, so it must not judge those.
- 2026-12-24: The local cargo cache holds glam 0.27 and nothing newer.
- 2026-12-24: The live validator is wrong about skins with several roots. It keeps the nodes above all joints so far, and when none is left it starts again with the next joint, so three joints under no common node pass while two fail. The specification asks for a common root. e3d reports it, and differs from the validator there on purpose.
- 2026-12-24: The validator stops with an exception on about one of 60 files with one changed property, for example `meshes[0]` = [-1] or a PNG whose first chunk is not IHDR. The comparison leaves those out and fails if they are more than 5 in 100.
- 2026-12-24: The validator says a wrong use of a buffer view for animation values twice for each sampler, and e3d says it twice too, as the recorded reports count it.
- 2026-12-24: What the validator cannot read counts as absent, and a list with one wrong element as a list that is not there. Most differences after the first version of the rules came from that, and none of the 287 recorded files showed it. Good files with one property changed did.
- 2026-12-24: A weight on a joint that is out of range or named twice does not count towards the sum of a vertex. The recorded reports show this in one file only.
- 2026-12-24: The order of attributes in a file matters: the first one sets the count that the others are compared with. serde_json sorts keys unless `preserve_order` is on.
- 2026-12-24: The builder's 580 live cases against the validator all pass, and the holdouts still find 11 wrong answers against the same validator. The same judge on the same kind of case is not enough: a second person picks other models and other properties.
