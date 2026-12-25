# Phase 2: light on the GPU

- 2026-12-25: The shares of three corners add up to 1 only within a rounding. A cut-out surface with 0.5 at every corner and a limit of 0.5 lost a fifth of its samples, and no scene of the judge showed it. Mixing by differences gives equal corners back exactly.
- 2026-12-25: That was only half of it. 0.7 x 0.5 against 0.35 needs the product with more digits than 32 bits have, rounded once. A pair of numbers and `fma` do that. Texels have to stay whole numbers until then, since 128 / 255 is rounded already.
- 2026-12-25: `relaxed` arithmetic may turn 1 + s * (x - 1) into another sum, which is no longer 1 where x is 1. All that makes the material is `safe`, and only the light of the lamps is `relaxed`.
- 2026-12-25: The cosine of a narrow spot is near 1 and has few digits left in 32 bits. Half the square between the two directions is the same number and keeps them.
- 2026-12-25: A broken texture of a cut-out surface needs no mark while triangles are filled. If its surface stays whole, it is found afterwards wherever nothing hides it.
- 2026-12-25: At 1920x1080 with smooth 2 the GPU takes 60 ms for Sponza, 13 ms for DamagedHelmet and 11 ms for the street, and one thread 3684, 1052 and 883 ms. In a run that timed the pieces of Sponza the GPU was at work for about 35 of 64 ms and the processor for the rest, so `view` needs that part faster to show 28 pictures a second there.
- 2026-12-25: Pieces of light with at most 40 million lamps on samples, a surface counted as 8 lamps, take 12 ms, and one took 21 ms on the busy machine.
- 2026-12-25: A check that writes into the current folder leaves its files in the repository when it fails. The first version of the check for `save gpu` left a file named `gpu`.
