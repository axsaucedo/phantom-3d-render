# Learnings: edges and depth

- 2026-12-25: The GPU rounds corners to 1/256 of a pixel, as far as 12 million samples show. The largest step that explains a difference is 0.71/256, which is the half diagonal of that grid.
- 2026-12-25: A corner that lies far outside the picture has too few digits in 32 bits. Cut such triangles in 64 bits before they go to the GPU, always from the same end of an edge so that neighbours stay closed.
- 2026-12-25: A viewport of 16384x16384 that starts outside the tile gives wrong triangles without any error. Move the corners in the shader and let the viewport be the tile.
- 2026-12-25: Metal says completed for work whose memory was thrown away. A picture that is empty is no error to it.
- 2026-12-25: A judge must not see the planted fault. The first version read the faulty triangles itself and found nothing wrong.
- 2026-12-25: The second of two equal triangles is excused by any rule about depth, since the depths are equal. It needs a rule of its own and a scene with twins.
- 2026-12-25: BoxAnimated has faces in one plane. A fifth of its samples see another triangle, and neither renderer is wrong.
- 2026-12-25: A search for a small step in fixed directions misses a needle. Try the nearest place in the triangle too.
