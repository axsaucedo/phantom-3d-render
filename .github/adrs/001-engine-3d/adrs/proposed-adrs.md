# Proposed decisions

Status: proposed. Two ADRs carry them: [ADR-001](ADR-001-engine.md) is the program, [ADR-002](ADR-002-checks.md) is how it is judged.

| Decision | Options | Recommended |
|---|---|---|
| How is a broken file found? | Check while reading: one pass, but reader and rules tangle. Check first on the plain JSON, then read: two passes, each simple | Check first |
| What does the rasteriser keep for each pixel? | The final colour: small, but nothing can be asked later. Which triangle and where in it, with colour worked out after: every question has an answer | Which triangle and where |
| How do agents and checks talk to it? | A library for Python: a binding to maintain. One program with one-line commands on stdin: works from any language and starts once | One-line commands |
| How is a scene file written? | TOML or JSON: a parser for free, wordy. The same one-line commands: nothing new to learn or to parse | The same commands |
| How is a script written? | A script language: his decision. A Rust trait: needs a build | A Rust trait |
| What judges colour? | Whole pictures: too loose, as measured. Each term alone, as raw numbers | Each term alone |
