# Spike 1: one triangle on the GPU without a window

2026-12-25, Apple M1 Max, macOS 27.3.1. **It works.** A plain Rust process draws a triangle with Metal, reads it back, and agrees with `e3d raw` on which pixels are hit, except within 0.002 pixels of an edge. Load of the machine during all timings: about 10.

Run it again from the root of the repository. The first run exits with 1 because of one steep triangle, see below. Do not start two checks with the same folder.

```sh
D=.github/adrs/002-gpu-renderer/research/spikes/triangle
cargo build -j 2 --release --manifest-path $D/Cargo.toml --target-dir tmp/target
uv run $D/check.py target/release/e3d tmp/target/release/triangle tmp/check 64x40:200 640x400:200
uv run $D/check.py target/release/e3d tmp/target/release/triangle tmp/check 3840x2160:20
```

## Answers

**1. No window, icon or focus.** `lsappinfo` names the same program in front before, during and after. It does not know our process while that is alive, and it does know the Dock, so the look-up works. AppKit is not linked.

**2. The difference.** The first triangle is written by hand, the others are random; some reach past the eye. e3d is the truth. How far a pixel is from an edge is worked out by the check, in 64 bits.

| Size | Triangles (seen) | Pixels hit | Other hit | Farthest from an edge | Distance, relative | Place, relative |
|---|---|---|---|---|---|---|
| 64x40 | 201 (115) | 11,406 | 2 | 0.0006 px | 3.2e-6 | 6.5e-6 |
| 640x400 | 201 (149) | 1,138,068 | 20 | 0.0016 px | 7.4e-6 | 1.7e-5 |
| 3840x2160 | 21 (14) | 1,903,271 | 20 | 0.0014 px | 3.6e-7 | 2.8e-7 |

- "Relative" is the largest difference divided by the distance from the eye. Limits set before the first run: 0.01 px and 1e-5. **One triangle is over:** its distance changes by 5.9% from one pixel to the next, and its place is wrong by 1.7e-5. The limit is left as it is. Spike 3 needs one that takes the steepness into account.
- **The GPU's own interpolation is not good enough:** wrong by up to 1.1e-3 at 64x40, 2.6e-4 at 640x400. That it shrinks with the size fits corners that are rounded to a fine grid before filling; this is not proven. The table uses our own arithmetic in the shader, from planes made in 64 bits. Counting pixels from near the triangle, not from the corner of the picture, made it about twice as good again.

**3. Planted faults.** Number of triangles over the limits, at 64x40, 640x400 and 3840x2160. All are noticed at each size.

| Fault | Fails | Shows in |
|---|---|---|
| A corner moved by 0.1 px | 117, 149, 14 | edges up to 0.096 px away, distance |
| The middle of a pixel at its corner | 127, 148, 14 | edges up to 0.71 px away |
| Flipped picture | 115, 149, 14 | everything |
| Front and back confused | 69, 89, 11 | whole triangles; only single-sided ones can show it |

Which of two surfaces is nearer is not tested, since there is one triangle.

**4. Unsafe.** 7 calls in 5 blocks, 11 lines, plus one line that links CoreGraphics, all in `gpu.rs` (112 lines): `objectAtIndexedSubscript` twice, `texture2DDescriptor...`, `setVertexBytes`, `setFragmentBytes`, `drawPrimitives`, `getBytes`. The rest of the crate denies unsafe code. e3d says `forbid`, which no file can lift: it has to become `deny`. Metal's own validation (`MTL_DEBUG_LAYER=1 MTL_SHADER_VALIDATION=1`) reports nothing.

**5. Times,** in ms.

| Step | Best | Range of the runs |
|---|---|---|
| Device and queue | 31 | 31 to 38 (10 runs) |
| Compile a shader that macOS has not seen | 43 | 43 to 59 (5 runs); the very first ever took 351 |
| Compile one it has seen | 2.0 | 2.0 to 2.1 (5 runs) |
| First frame, 640x400 / 3840x2160 | 1.6 / 9.0 | to 5.9 / 10.8 |
| Next frames, 640x400 / 3840x2160 | 0.25 / 0.65 | medians 0.31 to 0.35 / 1.0 to 1.1 |
| Read back, 640x400 / 3840x2160 | 0.17 / 8.6 | medians 0.19 to 0.22 / 9.1 to 9.2; the first 0.6 / 21 to 26 |

A pixel is 16 bytes here, so 3840x2160 is 133 MB. Reading back, not drawing, is what costs at that size. A shared buffer that is read in place is not tried.

**6. No device.** In a sandbox that may not open the GPU (`sandbox-exec -p '(version 1)(allow default)(deny iokit-open*)'`) Metal gives no device and an empty list. That is a plain `None` in Rust, no crash: `triangle: no GPU to draw on; macOS lists 0`, exit 1. Without CoreGraphics (`--features bare`) the device is still there on this macOS. Apple's documentation asks for the link, so keep it. A fault in the shader text is an ordinary error too, with line and column.

**7. Xcode.** Once built it links only CoreGraphics, Metal, Foundation, libobjc and libSystem. The compiler is a service of macOS in `/System/Library/Frameworks/Metal.framework` and had no file of Xcode open. It also runs when our process may not read Xcode's folders. Not tried: a Mac that has no Xcode. Building needs the linker that e3d needs already.

## New crates

- `objc2-metal` 0.3.2: the binding to Metal.
- `objc2-foundation` 0.3.2: the text and errors that Metal takes and gives.
- `objc2` 0.6.5: holds and releases Metal's objects.
- They bring `objc2-encode` and `bitflags`. None is in `FORBIDDEN.md`.
