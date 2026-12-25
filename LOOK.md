# The look

Everything e3d draws on a screen has one look: purple neon on very dark purple. The numbers live in one file, `src/show/look.rs`, and nothing else in the program names a colour. Two of them are kept for ph, a terminal multiplexer whose shader lights them up. It sets `PH_PANE`, and that is how e3d knows. Everywhere else purple, blue and pink take their place.

## Plain or drawn

Output that is not a terminal is plain: the JSON of `COMMANDS.md` and not one escape character. So is every output with `--json`, with `NO_COLOR` set, or with `TERM=dumb`. In a terminal `check`, `tree`, `at` and `compare` draw the same facts as a report, and errors on stderr have the red mark. `run` always answers in JSON.

## Colours

| Name | sRGB | Use |
|---|---|---|
| neon | 184,44,255 | Only when `PH_PANE` is set: titles, the active line, keys, the bar of time. The shader finds this colour and lights it |
| neon deep | 55,13,77 | Only when `PH_PANE` is set: the ground of a segment |
| purple, blue, pink | 168,112,255; 0,176,255; 255,94,135 | Everywhere else, for the same things. A line turns through the three and back in 56 cells |
| ground | 16,8,26 | The ground of a segment without `PH_PANE` |
| bright, dim | 230,230,230; 150,150,150 | Values, and labels |
| done, working, blocked, error, idle | 41,201,121; 79,163,255; 251,183,41; 255,92,92; 138,138,138 | States, and nothing else |

Marks: `●` done, `◐` working (it turns `◐◓◑◒`), `▲` blocked or warning, `✕` error, `○` idle or paused.

## Motion

Whatever moves goes from where it was to where it goes in 200 ms along `1 - (1 - u)^4`: fast, then settling. A key changes the state at once and the picture follows. A second key during it goes on from where the picture is. This holds for the camera, the bar of time and a mark that changes.

## Space

One blank cell between things in a line, two at the left of a report, one blank row between a title and what is under it, none at the top and bottom. Columns line up. No boxes made of lines around things that need none.

## Pictures and films

A scene keeps its own colours: nothing tints what a file says. What is ours is the ground: where nothing is, the colour goes from 14,10,28 at the top row to 38,24,72 at the bottom one, in linear light, by the middle of the row: `(row + 0.5) / height` of the way. It leans to blue on purpose, so the shader does not take a picture for neon. `DIFF.png` from `compare` goes from 16,8,26 for 0 through 55,13,77 at 0.25, 168,112,255 at 0.5 and 255,94,135 at 0.75 to white at 1, in straight sRGB steps.

## What is checked

That a pipe, `--json` and `NO_COLOR` give no escape character. That in a terminal every colour sent is one from the table or a mix of purple, blue and pink, that neon is sent exactly when `PH_PANE` is set, and that the ground of a picture is right at its corners. Whether it looks good, only an eye can say: `make look` shows every screen.
