# Dependencies

Looked at on 2026-12-25, offline: `Cargo.lock`, the licence fields of the crates on this Mac, and the local copy of the crates.io index. That copy is as old as the last time cargo asked for each crate, 2026-12-21 for `glam`, so something newer may be out there.

## What the program uses itself

| Crate | Here | Newest in the index | For | Licence |
|---|---|---|---|---|
| `glam` | 0.27.0 | **0.34.4** | vectors and matrices | MIT or Apache-2.0 |
| `png` | 0.18.1 | 0.18.1 | PNG in and out | MIT or Apache-2.0 |
| `zune-jpeg` | 0.5.17 | **0.5.19** | JPEG in | MIT, Apache-2.0 or Zlib |
| `rayon` | 1.12.0 | 1.12.0 | threads | MIT or Apache-2.0 |
| `serde_json` | 1.0.157 | 1.0.157 | JSON | MIT or Apache-2.0 |
| `objc2`, `objc2-foundation`, `objc2-metal` | 0.6.5, 0.3.2, 0.3.2 | the same | Metal, only on macOS | MIT; the last also Zlib or Apache-2.0 |

ffmpeg is a separate program that `film` starts. It is not packed with ours.

## What is pinned, and why

`Cargo.toml` names ranges in which cargo may take any compatible version. `Cargo.lock` names the exact ones, is committed, and is in the package. `make install` and `make dist` build with `--locked`. `cargo install` without `--locked` takes the newest that fit.

**glam 0.27.** The first commit of the program took "the newest in the local cargo cache", since nothing was downloaded, and 0.27.0 is the only one whose source is on this Mac. No other reason is written down, and nothing in the code is known to need the old one. Each 0.x of glam may break something, so this is a change to make by hand: raise it, build, and run `make test`, since the last bits of a product may change. It is not urgent: only plain maths on numbers of our own goes through it.

**zune-jpeg 0.5.17 and zune-core 0.5.5.** 0.5.19 and 0.5.6 fit the range, so `cargo update -p zune-jpeg` is enough. This crate reads files of strangers, so it is the first one to update before a release.

**miniz_oxide is there twice,** 0.8.9 for `png` and 0.9.1 for `flate2`. That goes away when `png` moves on.

All others are the newest that the index knows. `cargo audit` finds nothing in `Cargo.lock`, with the copy of its database on this Mac, which is from 2026-04-20. A newer one is a download.

## Licences of everything in Cargo.lock

39 entries besides our own. All may go into a program under MIT.

- MIT or Apache-2.0, as you like: `bitflags`, `cfg-if`, `crc32fast`, the three of `crossbeam`, `either`, `equivalent`, `fdeflate`, `flate2`, `glam`, `hashbrown`, `indexmap`, `itoa`, `png`, `proc-macro2`, `quote`, `rayon`, `rayon-core`, `serde`, `serde_core`, `serde_derive`, `serde_json`, `syn`.
- The same with one more to choose from: `adler2` (0BSD), `miniz_oxide` twice, `objc2-metal`, `zune-core` and `zune-jpeg` (Zlib).
- MIT: `objc2`, `objc2-encode`, `objc2-foundation`, `simd-adler32`, `zmij`.
- `memchr`: Unlicense or MIT.
- Zlib: `foldhash`, and `zlib-rs`, which is in the lock file and not in our build.
- `unicode-ident`: MIT or Apache-2.0, and Unicode-3.0. It only runs while building.

**Open:** MIT and Zlib ask that their notices go along with copies of the program. The archives of `make dist` have our own `LICENSE` and not those of the crates. Before the first public release they need a file with them, as `cargo about` makes it, which is not on this Mac.

## Oldest Rust

1.90 is the oldest toolchain on this Mac. `cargo check` passes with it, so `rust-version` says 1.90. The crates themselves ask for 1.85 at most, and our own code uses `let` in `if` chains, which came with 1.88. The README says 1.95.
