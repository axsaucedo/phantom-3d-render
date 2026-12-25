# Phase 4: views, films and sessions

- 2026-12-25: macOS keeps large blocks of memory that have grown by realloc, also after they are given back. A list that gets its full room at once leaves nothing behind. This made a session grow by 80 MB with each change of textures, and no check looked at memory.
- 2026-12-25: A piece of work cannot be shorter than its longest thread, so cutting by rows is not enough. What one thread does one after the other, here samples times lamps, needs its own limit.
- 2026-12-25: `view` was slow at 64x48 too, at 27 pictures a second. The loop counted the next picture from the end of its last wait, and each wait ends a few milliseconds late. The drawing had nothing to do with it.
- 2026-12-25: To ask for the size of the terminal starts stty, twice a second, in the loop that shows the pictures. A thread does it now. When it told of each look and not only of a new size, each was followed by a picture too many, and the rate went to 32.
- 2026-12-25: The first check of a session did not notice textures that were not renewed. Drawing the empty scene between the two models had thrown the old ones away. A fault that is planted has to be seen to fail, or the check proves nothing.
- 2026-12-25: The first start of a new shader takes about 280 ms for a small picture and each later one 160, against 125 in software. macOS keeps the compiled shader by itself, so no cache of our own is needed.
- 2026-12-25: ffmpeg is not what holds a film up at 1920x1080: 55 to 65 pictures a second come through.
