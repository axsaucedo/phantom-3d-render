# Getting started with e3d, the 3D renderer

**What was checked:** the drawing, `tree`, `compare` and the Python session of parts 3 and 4 were run for this page on 2026-12-26, and their output is real. No fresh reader has been through this version. Whatever was not run says so beside it.

## 1. What it is

`e3d` is a program that draws 3D scenes, as real pixels, inside a terminal pane. You, or an agent, say in short lines of text which models, lamps and cameras there are, and it gives back a moving picture, a PNG, a film, or the plain numbers behind each pixel. It is one command, with no window, no editor and no server.

![A terminal window with a jellyfish of light between brass rings on the left, and the text file of that scene on the right](docs/guide/window.png)

To see it move, in a pane of ph or Ghostty (`q` ends it):

```sh
target/release/e3d view examples/deep.scene --gpu
```

If the program is not there, `make -C renderer-3d build` makes it in about 40 seconds.

## 2. The idea, and the big decisions

**Think of a film set, and of ffmpeg.** The set: models are the props, made elsewhere and brought in. A scene says where each stands, which lamps shine and where the camera is. e3d is the crew that lights it and shoots. And like ffmpeg, it is one command that a person, a script or an agent can call, and it does its job without a window.

What it is **not** is a full game engine such as Godot or Unity. There is no editor, no physics, no sound and no input for a game. It has the part of such an engine that holds a scene together and draws it.

![The parts of e3d: models and lines of text go into the tree, two renderers draw it, and pictures and data come back to you or an agent](docs/guide/diagram-parts.png)

```mermaid
flowchart TD
    author["You, a script or an agent"]
    models["Models<br/>glTF files, made elsewhere"]
    text["A scene<br/>lines of text"]
    tree["The tree<br/>everything in the scene, and what moves it"]
    cpu["Renderer 1<br/>on the processor, the reference"]
    gpu["Renderer 2<br/>on the graphics card, fast"]
    out["What comes back<br/>pane, PNG, film,<br/>numbers and names as JSON"]
    author -->|writes| text
    models --> tree
    text --> tree
    tree --> cpu
    tree --> gpu
    cpu --> out
    gpu --> out
    out -->|how it looks, what is where| author
```

**It is written in Rust,** about 9,200 lines. Ours are the reading of models, the tree, both renderers, the light, the animation and the way into the terminal. Borrowed are small tools: vector maths, JSON, PNG and JPEG, sharing work among cores, and the bare connection to Apple's graphics card. ffmpeg, a separate program, packs the films.

These decisions shape everything else:

1. **We wrote the renderer ourselves.** That was in the brief: no finished engine and no finished renderer. The option that lost is to build on Bevy (a Rust game engine) or three.js (the usual one for the web). It would have given shadows and reflections in the first week. What we have in its place is a small program that we understand to the last formula, and an answer to the question whether agents can build such a thing and prove it right. If you want the richest picture for the least work, the borrowed way is the better one.

2. **Two renderers, and the slow one is the judge.** The first draws on the processor, simply and exactly. The second draws on the graphics card and has to give the same picture. The option that lost is only the graphics card, which is what most engines do. But then nothing says whether its picture is right. The price is that each new effect, such as shadows, has to be built twice.

3. **Metal, so the fast renderer is for Macs only.** Metal is Apple's own way to the graphics card. The option that lost is wgpu, a layer that works on every system. It hides the details that we had to control to match the first renderer, and it is a borrowed renderer in part. The first renderer does not need a Mac, but we have never started it on another system.

4. **glTF is the only way in for shapes.** glTF is the common format for 3D models, and Blender and most tools can save it. The option that lost is several formats, or commands such as "make a cube". One format could be checked to the bottom, against its official test files. The price is real: **e3d cannot make a shape.** An agent that wants a cube has to write a glTF file first.

5. **The scene is a tree, as in Godot.** A thing can hang on another: turn the arm, and the lamp at its end moves along. The order in which things wake, act and leave is copied from Godot and compared with it. The option that lost is a flat list, which many modern engines use since it is faster for ten thousand moving things. A tree is easier to think in, and a name such as `room/lamp` says where to find it.

6. **The interface is lines of text, and not a library.** Every change is one line, such as `set room/lamp power=60`, and every answer is one line of JSON. The options that lost are a library for JavaScript or Python, and an MCP server (a common way to hand tools to agents). Lines work from every language, and an agent can try them in a shell with nothing to install. The price is comfort: loops and sums have to live in your own program.

7. **Pictures go into the terminal you have.** We use the picture protocol of kitty, a terminal, which Ghostty and ph know too. The options that lost are a window of its own and a page in a browser. They would work for more people, but leave the place where you and your agents work.

8. **Others decide what is right.** The answers of e3d are compared with Blender, Godot and the official checker for glTF. The option that lost is the usual one: save pictures of today and complain when they change. That tells you "changed", never "wrong". Part 5 shows how far this carries.

## 3. The interface

**Is there an SDK?** No. There is nothing to import. There are three doors to the same scene, from simple to deep:

| Door | What it is | Good for | Who runs it |
|---|---|---|---|
| **A scene file** | a text file, one line for each thing | a scene that you want to keep | `e3d draw`, `view` and `film` read it |
| **A conversation** | `e3d run`: you send a line, it answers a line | building, changing and asking, from any language | your program starts e3d and talks to it |
| **A script in Rust** | behaviour that lives inside e3d | motion that follows a rule, in each picture | it is part of e3d, so a new one needs a new build |

The commands:

| Command | What it gives back | Who it is for |
|---|---|---|
| `view` | the scene, moving, in the pane; the arrow keys turn it | you |
| `draw` | one PNG | both |
| `film` | an mp4 | both |
| `tree` | every part of the scene, with its place, and the animations | an agent |
| `at` | what is at one pixel: its name, how far away, which way it faces | an agent |
| `raw` | the same for every pixel at once, as tables of numbers | an agent, a program |
| `compare` | how different two pictures look, as a number from 0 to 1 | an agent |
| `check` | what is wrong with a model file, and where | both |
| `run` | a conversation about one scene | an agent |

In a terminal the answers are drawn for you. For a program that reads them they are JSON, without being asked.

**The smallest real example.** This is a whole scene:

```text
# a knot that turns in pink light
add room node pos=0,1,0
add room/knot model file=examples/knot.glb
add room/lamp lamp pos=2,2,3 power=80 color=1,0.3,0.7
script room spin speed=45
```

- **`# ...`** is a note for people. e3d skips it.
- **`add room node pos=0,1,0`** makes an empty holder and names it `room`. We chose that name; it has no meaning for e3d. `node` is the word for a part with nothing to see. `pos` is its place in metres: right, up, towards you. So it hangs 1 metre up.
- **`add room/knot model file=...`** hangs a model on `room`. The slash says on what, as in a folder. The file has the shape, its colours and textures. This one also has four small lamps of its own. `file` can also name another scene file, so scenes can be built from scenes.
- **`add room/lamp lamp pos=2,2,3 ...`** hangs a lamp there. Its place is counted from `room`, not from the middle of the world. `power=80` is its brightness in candela; one candle has about 1. `color` is red, green and blue, from 0 to 1.
- **`script room spin speed=45`** lets `room` turn, 45 degrees a second, and all that hangs on it turns along, the lamp too. `spin` is a behaviour that is built into e3d.

There is no camera in it, so e3d stands where everything fits into the picture. The kinds that you can add are `node`, `model`, `sun`, `lamp`, `spot` and `camera`.

**Who runs the scene, and where is the loop?** e3d. `view` draws up to 30 pictures a second. For each it moves the animations first, then asks each script. In a conversation nothing moves by itself: time passes only when you send `step 0.5`. That is on purpose, so that an agent gets the same answer each time.

**Which scripts are there?** Two. `spin` turns a part, and `probe` writes down when it is called, which is for testing. That is thin. A third takes about 10 lines of Rust and a new build. The README has one, which lets a part hop. I have not run it for this page.

**Why no scripts in JavaScript, as in the 2D engine?** We took the smallest thing that worked, and left a script language to you. So the two engines are not alike today: a 2D project is a program that the engine runs, and a 3D scene is a list of things that a program outside changes. To make them alike, e3d would run a JavaScript file with the same kind of words. My guess is some 500 to 1,000 lines, a few days, and two ways to do the same thing that both need checks. It is question 1 in part 10.

**Is it held back by the text lines?** For building and asking, no. For motion of hundreds of parts in each picture, driven from outside, it would be, since each part needs a line and an answer. We have not measured where that begins.

**What if a line is wrong?** It changes nothing, the answer says what is wrong, and the conversation goes on.

## 4. What building with it looks like

**Step 1: get a model.** From Blender, from a download, or written by a program. The models in our examples are written by a Python program from formulas, such as "a tube along this curve". There is no way round this step.

**Step 2: ask whether the file is sound.** `e3d check model.glb` names each error and its place, with the names of the official glTF checker.

**Step 3: write the scene.** The five lines above. This saves them, draws them and shows what is in the scene:

```sh
cat > tmp/first.scene <<'END'
add room node pos=0,1,0
add room/knot model file=examples/knot.glb
add room/lamp lamp pos=2,2,3 power=80 color=1,0.3,0.7
script room spin speed=45
END
target/release/e3d draw tmp/first.scene -o tmp/first.png
target/release/e3d tree tmp/first.scene
```

```text
  ● tmp/first.png 640x400
   e3d tree  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━ 8 nodes

  room                             0.000     1.000     0.000
    knot      model                0.000     1.000     0.000
      knot    mesh                 0.000     1.000     0.000
      key     lamp                 1.800     3.200     2.600
      violet  lamp                -2.600     1.600     1.400
      pink    lamp                 1.600    -1.200     1.200
      blue    lamp                 0.400     2.600    -2.200
    lamp      lamp                 2.000     3.000     3.000

  ○ turn 8.00 s
```

The numbers are places in the world. The lamp has 3 as its height: 1 from `room` and 2 of its own.

**Step 4: look, change, look again.** For you that is `e3d view` and an editor; `view` does not notice a saved file, so end it and start it again. For an agent it is a conversation.

### How an agent does it

![How an agent works with e3d run: it sends a line and gets an answer, asks for data, draws a picture, looks at it, and saves](docs/guide/diagram-agent.png)

```mermaid
sequenceDiagram
    participant A as Agent
    participant E as e3d run
    A->>E: add, set, move or remove a part
    E-->>A: ok, or what is wrong
    A->>E: step 1
    E-->>A: ok, the time, and what the scripts did
    A->>E: at 260 100, or tree
    E-->>A: data: names, places, distances
    A->>E: draw talk.png
    E-->>A: ok, and a picture that the agent opens and looks at
    Note over A: right? if not, change a line
    A->>E: save talk.scene
    E-->>A: ok, a scene file to keep
```

This is all it takes in Python, with nothing to install:

```python
import json, subprocess
E3D = "target/release/e3d"
talk = subprocess.Popen([E3D, "run", "tmp/first.scene"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
def ask(line=None):
    if line:
        talk.stdin.write(line + "\n")
        talk.stdin.flush()
    return json.loads(talk.stdout.readline())

print("open  ", ask())
print("add   ", ask("add room/blue lamp pos=-3,1,2 power=40 color=0.3,0.6,1"))
print("slip  ", ask("set room/blu power=90"))
print("step  ", ask("step 1"))
print("draw  ", ask("draw tmp/talk.png"))
print("at    ", ask("at 260 100")["node"])
print("save  ", ask("save tmp/talk.scene"))
```

`talk` is e3d, started once and kept open. `ask` is ours, five lines: it sends a line and reads the answer. The rest is the conversation, with one slip on purpose. It answers:

```text
open   {'ok': True}
add    {'ok': True}
slip   {'error': 'no node room/blu'}
step   {'ok': True, 'time': 1}
draw   {'ok': True}
at     room/knot/knot
save   {'ok': True}
```

![The knot twice: on the left as the file says, on the right a second later, turned by 45 degrees, with a blue lamp added](docs/guide/build.png)

*Left the scene of step 3, right the picture that the conversation drew.*

**What the agent has to bring itself:** the shapes, and taste. e3d tells it that the knot is at that pixel. Whether the scene looks good it has to see in the picture, or ask you.

**Nobody has tried the full loop.** Our agents built the examples while they built e3d. No agent has yet been given only the documentation and the task "make me a scene". That is the first trial in part 9.

## 5. How its work is verified

There are two questions, and only the first has a strong answer today. Is **e3d** right? And is **a scene** that somebody builds with it right?

![How a change to e3d is checked, step by step, and beside it how a scene is checked, which ends with somebody looking](docs/guide/diagram-checks.png)

```mermaid
flowchart TD
    change["A change to e3d"]
    outside["Compared with others<br/>Blender, Godot, the glTF checker"]
    formula["Compared with the formulas<br/>of the glTF standard"]
    own["Our own rules<br/>speed, look, errors, the terminal"]
    twin["The fast renderer against<br/>the exact one, sample by sample"]
    hidden["Hidden checks<br/>by an agent that did not build it"]
    faults["Planted faults<br/>do the checks notice?"]
    stranger["A stranger tries to break it"]
    good["Merged"]
    scene["A scene that you or an agent built"]
    tools["check, tree, at, compare<br/>tools, but no verdict"]
    eye["Somebody looks"]
    change --> outside --> twin
    change --> formula --> twin
    change --> own --> hidden
    twin --> hidden
    hidden --> stranger --> good
    faults -.->|tests the checks| hidden
    scene --> tools --> eye
```

**For e3d itself:**

| Check | Catches | Does not catch |
|---|---|---|
| Blender, on about 100 public models | a wrong shape, pose, place or term of light | what Blender itself does differently or wrong |
| Godot, on random changes to a tree | a wrong order or place when parts come, move and go | the few cases where Godot itself breaks |
| The official glTF checker | an error in a file that we miss or invent | whether a sound file is drawn well |
| The formulas of the standard | light that Blender cannot show alone | a formula that we read wrongly twice |
| Fast against exact renderer | almost any fault in the fast one | a fault that both share, such as in reading files |
| Hidden checks, 3,299 of them | what the builder did not think of, and what a repair breaks | what their author did not think of either |
| 151 planted faults | a check that is asleep | faults that nobody thought to plant |

**What is strong.** 81 of the 176 groups of checks take their answers from somebody else: another program, recorded data or a published standard. All 151 planted faults were noticed. The hidden checks earned their place: a change that made `check` faster lost two kinds of error, everything visible stayed green, and the hidden ones caught it.

**What is thin.**

- **Beauty.** Nothing says whether a picture looks good. Ten models beside Blender are close: nine differ by less than 0.01, where 1 is black against white. But we left out shadows on both sides.
- **The other 95 groups are our own rules:** errors, speed, the look, the terminal. They say that e3d does what we wrote down, not that we wrote down the right thing.
- **The terminal is mostly played by a script.** We saw real windows only in a few trials.
- **Speed checks fail on a busy Mac,** though nothing is wrong. In the last full run four groups failed that way and passed alone.
- **One Mac.** Nothing was run on another machine or system.

**For a scene that somebody builds, there is no verdict.** The 2D engine has `look`, which lists what is wrong, and `test`, which plays a story and says yes or no. e3d has only the tools for it: `tree` for places, `at` for what is seen, `compare` for "has it changed". An agent has to write its own small program that asks and decides. Nothing tells it that a lamp stands inside a wall, that a part floats, or that the camera sees nothing but darkness.

**A better way** would be a command that looks at a scene from several sides and at several times, puts the pictures on one sheet, and lists plain mistakes: parts that no camera sees, parts far from all others, a picture that is nearly black or nearly white, lamps that light nothing. It would use numbers that e3d has already. It is what I would build first.

## 6. What the demos and trials taught

| Trial | Built to test | What it taught | The limit it found |
|---|---|---|---|
| The jellyfish (`examples/deep.scene`) | see-through skin, bones, seven lamps and rings that turn inside rings, all at once and in motion | text lines are enough for a rich scene | every shape had to be written by a program first |
| The street (`scenes/street.scene`) | models from different makers in one scene, one riding on another | a model can ride on a part inside another model, and a scene file is enough to say so | nothing stops two models from standing in each other |
| The knot (`examples/knot.glb`) | metal with fine relief | relief without more triangles works | metal without surroundings to mirror looks dark |
| Ten models beside Blender | whether the light is right as a whole | nine nearly the same | a hall with fine far textures is furthest off, 0.044 |
| A hundred public models | reading what others really make | 145 of 157 load | 12 need additions to glTF that we lack |
| A stranger with only the README | whether it survives other people | in one hour, faults that 170 groups of checks had not asked about: keys ignored during a slow picture, files that claim to be huge. All repaired | it was one stranger, an agent, on this Mac |

## 7. Limits of the product

- **No shadows and no reflections.** You see it at once: things seem to float a little over the floor, and polished metal looks dark. It matters for every scene that should look real. This is the largest gap.
- **It makes no shapes.** Not even a cube or a floor. It matters each time an agent starts from nothing.
- **Fine patterns far away shimmer** in motion, such as a tiled floor in a long hall. You would see it in films, not in single pictures. `--smooth 4` makes it better and about four times slower on the processor.
- **Only two behaviours, and new ones need Rust.** It matters as soon as something should react.
- **No mouse.** `view` knows only keys that turn the camera. You cannot click on a part, though e3d knows what is under each pixel.
- **`view` does not reload a file that you save.** You end it and start it again.
- **Some downloaded models are refused,** for example those packed with Draco, a way to make files smaller. It says so by name. In our set of public samples it was 1 in 13.
- **Fast drawing on Macs only.** Elsewhere the exact renderer should work and has never been tried.
- **Small pictures gain nothing from the graphics card.** Starting it costs as much as it saves. It pays in `view`, in films and in large pictures.
- **Rare, and probably never yours:** a part more than about 10 million kilometres away spoils what is near, and see-through surfaces that lie exactly in one plane can swap places.

## 8. What we learned

- **A picture that looks right proves little.** In a trial, a picture that was 10% too bright passed a usual comparison in 5 of 6 cases. So we check each part of the light by itself.
- **The judges are wrong too.** Blender turns bones slightly wrongly between two key moments, and the official glTF checker misses a rule. Each had to be proved before we could trust it.
- **Most faults were in the description, not in the code.** Whenever two agents read a sentence differently, the sentence was at fault. Writing the hidden checks first found those early.
- **An agent whose only task is to break things finds what friendly checks miss.** One found holes in surfaces within 5 minutes, after 121 test scenes had passed.
- **Cheap to look at is not cheap to run.** `view` once wrote up to 185 MB a second to your disk, and nobody noticed until it was measured. Now it writes none.
- **Two renderers are worth their price for being right, and cost it with every new effect.**

## 9. What could come next

**What the brief asked for:** a renderer and a small scene tree in the spirit of Godot, first on the processor and then on the graphics card, shown in the pane, and then a program that others could install. All of that is built. An editor was left out on purpose. Shadows and reflections were never promised, and are what one misses first.

Candidates, in the order I would take them:

1. **A verdict on scenes,** as in part 5: one sheet of pictures and a list of plain mistakes. A few days. It makes agents much better at using everything else.
2. **Simple shapes:** `add room/floor box size=4,0.1,4`, and ball, tube and plane. A day or two. An agent could then start from an empty file.
3. **Shadows,** from the sun and one kind of lamp first. About a week, since both renderers need them. The largest gain for the eye.
4. **Light from the surroundings,** so that metal has something to mirror. About a week, for the same reason.
5. **Behaviour in JavaScript,** and clicks on parts, so that a scene can react. A week or more.
6. **One stage with the 2D engine:** a 3D scene as one part of a 2D page. Not thought through yet.

These lengths are guesses.

**Projects that would test it hardest:**

- **An agent with only the documentation and one sentence,** such as "a lighthouse at night whose beam turns". It tests the interface, and will at once hit the missing shapes.
- **Your agents as a small 3D town** that changes while they work. It tests long runs, many changes from outside and, without clicks, the lack of them.
- **A data picture with 10,000 bars.** It tests how many parts the text lines and the tree can carry.
- **A model of yours,** straight out of Blender. Nobody has tried one that was not a sample.

## 10. Decisions

**Chosen on purpose, and true of the whole design:** a renderer and not a game engine. Written by us and not borrowed. Two renderers, the exact one as the judge. One format for models. Lines of text and no library. The terminal and no window. Nothing goes over the network.

### Questions for you

1. **Should 3D scenes be scripted in JavaScript, with words like those of the 2D engine?** Yes: agents learn one way for both, and scenes can react, for about a week of work and a larger program. No: it stays a tool that other programs drive, small and easy to check. I recommend yes, but after the verdict and the shapes.
2. **Is this for making pictures, or for things that you use?** Pictures: next come shadows and light from the surroundings. Things that you use: next come clicks, behaviour and one stage with the 2D engine. This decides the order of everything. I lean to the second, since the pane is what other renderers do not have.
3. **May we borrow from now on?** Yes: shadows and reflections could come from a finished renderer in days, but then the fast one is no longer ours, and the exact one has to follow or stop being the judge. No: each effect costs about a week, and stays checked. I recommend no, as long as being right matters more than being rich.
4. **Should the exact renderer keep up with each new effect?** Yes: every effect is built twice, and each is proved. No: new effects come twice as fast, and are only compared with Blender. I recommend yes for shadows, and asking again after that.
5. **Should it run on Linux too?** Yes: somebody tries the exact renderer there, which may work today, and the fast one would need a second version for other graphics cards. No: Mac only becomes a stated choice, as you made it for the 2D engine. I recommend no for the fast one.

### Small choices, and how to undo them

| Choice | Undo |
|---|---|
| A scene without lamps gets one sun and some light from all sides | `--ambient 0`, or add a lamp |
| Time in `view` stops after 10 minutes without a key | `--rest 0` |
| `draw` uses the exact renderer unless told otherwise | `--gpu` |
| A command never writes over a file that it has read | ask for a word that allows it |
| At most 1,000,000 parts and 4 GB of textures, so that a broken file cannot take all memory | ask for other numbers |
| One old check is red, since it expects `add` to be refused, from before `add` was built | say yes, and one line changes |

## 11. Where to read more

- [COMMANDS.md](COMMANDS.md): every command and every word of a scene, exactly. This is what an agent reads.
- [README.md](README.md): the page for a stranger, with speeds and a list of similar programs.
- [docs/design.md](docs/design.md): how it works inside, on one page.
- [WALKTHROUGH.md](WALKTHROUGH.md): 23 small things to try, with pictures.
- [DECISIONS.md](DECISIONS.md): every choice, large and small, with its reason.
- [The design record](.github/adrs/): the research and trials behind the big decisions.
