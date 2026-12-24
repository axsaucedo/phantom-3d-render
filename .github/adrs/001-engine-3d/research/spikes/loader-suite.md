# Loader suite: what the validator's test data asks for

Date: 2026-12-24. Data: KhronosGroup/glTF-Validator at `40a561d`. Scripts: `loader-suite/table.py` prints the whole table, `loader-suite/confirm.cjs` runs the live check.

## Answer

The honest size of feature 1 is 287 files: 263 core and 24 for our three extensions. 203 of them must be refused, with 110 different error codes. 84 must load. The other 95 files test extensions that version 1 does not have.

| Group | Files | Worst is an error | Warning | Information | Clean |
|---|---|---|---|---|---|
| Core | 263 | 190 | 37 | 30 | 6 |
| KHR_lights_punctual | 17 | 10 | 3 | 4 | 0 |
| KHR_materials_unlit | 3 | 1 | 1 | 1 | 0 |
| KHR_texture_transform | 4 | 2 | 1 | 1 | 0 |
| 19 other extensions | 95 | 44 | 25 | 26 | 0 |

All 382 files give 163 codes, 117 of them errors. Most error codes have a single file. The table of code, severity, files and core or extension is printed with:

```
python3 table.py <validator checkout>
```

## How a test states its answer

Beside each `name.gltf` or `name.glb` lies the same name with `.report.json` added. The validator's own test compares the whole report and leaves out only the validator version. Each entry in `issues.messages` has:

- `code`: a fixed name such as `ACCESSOR_TOO_LONG`.
- `severity`: 0 error, 1 warning, 2 information, 3 hint. In this data a code always has the same severity.
- `message`: English text with the values filled in.
- `pointer`: a JSON pointer such as `/accessors/2/byteOffset`. Faults of the GLB container have `offset` instead, in bytes. Every message has one of the two.

The same error can appear twice at the same place: 9 of the 287 files do it, so the comparison counts repeats.

## Are the stored reports true?

Yes for what we need. The npm package `gltf-validator` 2.0.0-dev.3.10, unpacked in `./tmp` without an install, ran over all 382 files and not only a sample:

- 356 reports are identical, 11 more differ only in the message text, 15 differ in code, severity or place.
- 13 of the 15 are for `KHR_materials_retroreflection` and the three `KHR_node_*` extensions, which the package does not know.
- `buffer/non_relative_uri.gltf` differs because our script answers a web address with a failed read. That is our script and not the data.
- `skin/ignored_parent_transform.gltf` differs for real: the checkout has two messages where the package has one. Neither is an error.

The live validator finds no error in 314 of the 316 sample model files. The other two are over 30 MB and were not run. So a loader that refuses every error still loads at least those 314.

## Proposal for feature 1

1. The 287 files count. A file is refused exactly when its report has an error.
2. For the 203 refused files, the errors must match in code and place, with repeats counted. The message text does not count: it holds words of the validator's JSON parser and changed between versions.
3. Warnings, information and hints are not asked for. They are advice, such as "this object may be unused" in most files. This leaves out 23 warning codes in the core group.
4. In `mesh/uv.gltf` two of the seven errors come from `KHR_materials_pbrSpecularGlossiness`, which we do not read. All seven have the same code and place, so this one file expects five.
5. The 84 good files and the sample models must load.

Seven documented codes have no file at all, among them `ACCESSOR_SPARSE_INDEX_OOB` and `ACCESSOR_SPARSE_INDICES_NON_INCREASING`. A loader that uses a sparse index out of range would not be noticed by this suite, so those two need files of our own, with the live validator as the judge.

110 codes are more than a loader needs in order to draw. If time runs short, split by group (container, structure, accessors, animation, skins, images) and report the share that passes, rather than dropping files quietly.
