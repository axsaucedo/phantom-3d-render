# Learnings: the pane

- 2026-12-25: APFS counts bytes at once for a file that is made with room for it, by writing or by F_PREALLOCATE. A file that is only made longer counts nothing, and on a full disk nothing fails then: the picture is lost without a word. So the room is written once.
- 2026-12-25: A lock on the folder (flock) says better than the number of the process whether a view runs. The system opens it after KILL, keeps it through STOP, and a number that is used again does not matter.
- 2026-12-25: After a stop, read on the terminal gives "interrupted" once. Taken for the end of the terminal, it ended the program with `fg`.
- 2026-12-25: A program that catches TSTP and then stops itself with SIGSTOP stands still for ever in a pane without a shell. Another program of the same group shows it: the system does not stop that one.
- 2026-12-25: Answers that are on their way when a program ends are typed into the shell. One more question, and waiting for its answer, takes them out of the way. In tmux it has to go to the terminal outside.
- 2026-12-25: The screen of macOS makes 16 colours of the 256 that it gets, also with `term screen-256color` and `Co#256`.
- 2026-12-25: The table of row marks in the program has 141 entries, so a picture has at most 141 rows.
- 2026-12-25: Under the wrapper for heavy jobs (taskpolicy utility) no program reaches 30 pictures a second, not even with pictures of 64x40 that cost nothing: the program from before the flow control gives 6 a second and the new one 6 to 9, in a terminal of our own and in ph. So the two checks about pace and motion say nothing there.
- 2026-12-25: At a load of 300 to 440 a terminal may answer the first question after more than a second. view now asks the rest when it does, and does not stay with half blocks.
- 2026-12-26: The thread that draws may be busy for minutes, so whatever has to work always (a key that ends, a signal, the end of the screen) belongs to a thread that only listens. Who puts the screen back is decided by one lock: whoever takes the text writes it.
- 2026-12-26: An answer of a terminal can break off anywhere. A parser that waits for the end of a string without a limit of time swallows every key after it.
- 2026-12-26: The numbers of a colour command are also numbers that a colour may have. A search for "8;2;" works until a colour is 8,2,0. A sequence is read from its escape to its last letter.
- 2026-12-26: The release build aborts on a panic, so nothing that puts the terminal back in a drop runs. A panic hook still does, in the thread that failed, and it can do what the end by a signal does.
