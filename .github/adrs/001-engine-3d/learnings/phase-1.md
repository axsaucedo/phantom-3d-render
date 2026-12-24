# Learnings: phase 1, loading

- 2026-12-24: The validator does not compare `min` and `max` of an accessor that has neither a buffer view nor sparse values. Its data has 17 good files that declare bounds their zeros do not reach.
- 2026-12-24: The validator reads an empty JSON chunk, and reports bad JSON, only when another chunk follows it. An empty one at the end gives one error, not two.
- 2026-12-24: The declared `min` and `max` of the sample models are a free check of reading accessors: they hold in all 316 files.
- 2026-12-24: IridescenceSuzanne requires its extension only as GLB. Its glTF form opens, so the 12 refused models are counted by their glTF form.
- 2026-12-24: The reader of the Blender spike ignores the padding between the columns of small matrices. Of 96,518 accessors only the three in `get_elements_matrix.gltf` differ from ours because of it, so it must not judge those.
- 2026-12-24: The local cargo cache holds glam 0.27 and nothing newer.
