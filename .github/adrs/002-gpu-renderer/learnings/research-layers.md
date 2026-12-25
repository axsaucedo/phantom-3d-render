# Learnings: see-through layers (spike 4)

- 2026-12-25: Peeling from the back gives the order in which e3d mixes, so one colour a sample is enough. From the front all layers would have to be kept.
- 2026-12-25: Counting the layers first costs one pass and one number read for each tile. It gives the end, and it is a witness for lost layers that needs no reference.
- 2026-12-25: The sample models have at most 4 see-through layers. The hard cases are all made ones.
- 2026-12-25: In one plane that faces the eye the software renderer does not put the first triangle in front. Its depths differ by one or two units in the last place of 64 bits, and that gives another order in 40% of the samples. The GPU has equal depths there and follows the number.
- 2026-12-25: MosquitoInAmber has no BLEND. Its glass is transmission.
- 2026-12-25: A planted fault took 1 from a count of 0 and kept the GPU at work in short pieces for four minutes. A loop over GPU work needs a check of its end, faults too.
- 2026-12-25: The time of peeling grows with the square of the layers: 26 layers take 0.1 s at 4K with smooth 2, 200 take 28 s.
