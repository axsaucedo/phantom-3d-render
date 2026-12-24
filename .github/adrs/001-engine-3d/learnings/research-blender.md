# Learnings: Blender as the reference for geometry

- 2026-12-24: Blender agrees with a reader written from the specification on 99 of 100 models at rest and on 114 of 114 poses at keys. The one failure is a crash in its importer.
- 2026-12-24: Between keys Blender is not a reference for rotations (straight line in place of slerp) or for cubic curves (tangents dropped). Use the formulas of the specification there.
- 2026-12-24: At rest most models with bones stand in their bind pose, so ignoring the weights shows in 3 models only. Bones and shapes have to be checked in motion.
- 2026-12-24: One fault, the front and back swapped, made 91 of 100 models fail. The same silhouette hides it completely for closed models, so distance and normal are what count.
- 2026-12-24: Files hold rotations that are not quite unit. The engine has to make them unit before it builds a matrix.
- 2026-12-24: The front of a skinned mesh is set by the skeleton or the lowest node above its joints, not by the mesh's own node. No sample model tests this and Blender gets it wrong for a mirrored root joint.
- 2026-12-24: Importing 10,000 nodes takes Blender over 5 minutes, while a scene of a million triangles takes 4 seconds. Nodes cost, triangles do not.
