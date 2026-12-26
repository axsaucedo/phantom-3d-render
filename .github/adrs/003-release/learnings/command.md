# Learnings: the command, install and Linux

- 2026-12-25: A program without unsafe code cannot catch a signal. A small shell that holds the other end of a pipe notices the end of the program however it comes, also by KILL, and tidies up. ffmpeg gets the same pipe as its standard output, so the shell waits for it too.
- 2026-12-25: `-o /dev/stdout` with the output sent to a file is a regular file by its metadata. Anything under /dev is written directly, or the rename would go wrong.
- 2026-12-25: A limit on the length of a file (`RLIMIT_FSIZE`) stands in for a full disk without mounting one. Python sets SIGXFSZ back for a child unless `restore_signals=False`, and then the kernel ends the program in place of giving an error.
- 2026-12-25: `rustc` puts the folder of the crates, and so the user's name, into the program, and tar puts the user's name into the archive. `--remap-path-prefix` and `--numeric-owner` take them out.
- 2026-12-25: The toolchain that cargo uses here has no Linux libraries, another one has. `make dist` looks through all that rustup has.
- 2026-12-26: Checks with small files saw none of the lists that were searched for each element. One file with 200,000 of everything finds them all, and it is small on the disk.
- 2026-12-26: Under the same name a file can come by a link, by another spelling and by a second hard link. Only its device and number say that it is the same.
- 2026-12-25: An error of decoding that was kept counted for ever as "a pixel needed it". What is wrong with a thing and who asked for it are two facts.
- 2026-12-26: The heads of the pictures tell what a scene will take, to within a few MB of what the system measures: 1.88 GB against 1.89 for a JPEG of 16384x16384, 2.95 against 2.97 with the GPU. So a limit can be told before anything is decoded, and with the same words whatever the threads do.
- 2026-12-26: "Passed before" is not one fact when paths are followed: passed by an earlier path means nothing new, passed by this same path means a ring. Making a check linear lost two errors because the topics had no ring near the joints of a skin. Whoever makes an algorithm faster should run the old program against the new one on every file there is, and on random ones of the kind that the change is about.
- 2026-12-26: A question that every node is asked must look at the cheap part first. The walk to the root before "has it a camera?" made a chain of 50,000 nodes take 52 s.
