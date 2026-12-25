# Learnings: time of the software renderer (spike 5)

- 2026-12-25: With a GPU that costs nothing a whole `draw` gets 1.3 to 10 times faster and no more, because decoding and PNG stay. Speed has to be compared from the pose to the pixels in memory.
- 2026-12-25: The curve to 8 bits takes 36 ns a pixel, half of the time of the walking man at 1080p with one point a pixel. It does not depend on the scene.
- 2026-12-25: `Shapes::of` is not the slow part. `Frame::new` takes six times as long for a million triangles.
- 2026-12-25: With a fast renderer ffmpeg becomes the limit of a film, 17 to 26 pictures a second at 4K on two threads, and the view stops at the 30 a second it sets itself.
