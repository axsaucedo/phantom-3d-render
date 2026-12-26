# Learnings: the command, install and Linux

- 2026-12-25: A program without unsafe code cannot catch a signal. A small shell that holds the other end of a pipe notices the end of the program however it comes, also by KILL, and tidies up. ffmpeg gets the same pipe as its standard output, so the shell waits for it too.
- 2026-12-25: `-o /dev/stdout` with the output sent to a file is a regular file by its metadata. Anything under /dev is written directly, or the rename would go wrong.
- 2026-12-25: A limit on the length of a file (`RLIMIT_FSIZE`) stands in for a full disk without mounting one. Python sets SIGXFSZ back for a child unless `restore_signals=False`, and then the kernel ends the program in place of giving an error.
- 2026-12-25: `rustc` puts the folder of the crates, and so the user's name, into the program, and tar puts the user's name into the archive. `--remap-path-prefix` and `--numeric-owner` take them out.
- 2026-12-25: The toolchain that cargo uses here has no Linux libraries, another one has. `make dist` looks through all that rustup has.
- 2026-12-26: Checks with small files saw none of the lists that were searched for each element. One file with 200,000 of everything finds them all, and it is small on the disk.
- 2026-12-26: Under the same name a file can come by a link, by another spelling and by a second hard link. Only its device and number say that it is the same.
- 2026-12-25: An error of decoding that was kept counted for ever as "a pixel needed it". What is wrong with a thing and who asked for it are two facts.
