# Braki graph editor

A terminal version of the release pipeline from [braki.dev](https://braki.dev/). Drag a block and its connections follow it. Select **Code** to see a read-only Braki diagram generated from the current blocks and links.

![Release pipeline captured from the editor's Kitty RGB stream](preview.png)

## Run

From the root of this checkout, use Blood 0.0.20 on Linux or WSL. In Alacritty, ANSI mode uses terminal text, box outlines and arrows. Try 120 columns and 30 rows or larger. Smaller layouts shorten controls and wrap or clip long labels. See [terminal output](../../README.md#terminal-output) for overrides. The 1280 × 720 logical layout scales to the terminal. A wide window gives the graph more room.

```sh
blood pkg fetch
cd examples/braki
blood build --release -o braki
./braki
```

Glass panels, reflections and bloom use the GPU when available. The demo falls back to the CPU automatically. Run `RENDER_GPU_DEBUG=1 ./braki` to see the selected device or `RENDER_BACKEND=cpu ./braki` to force CPU rendering.

Kitty graphics and SIXEL draw text from outlines at the fitted pixel resolution. If WSL or a terminal bridge hides pixel dimensions, set the cell size in physical pixels (width × height). For a 13 × 29 cell, run

```sh
RENDER_CELL=13x29 ./braki
```

Windows Terminal reports a virtual SIXEL grid. For stretched graphics there, use `RENDER_DISPLAY_CELL` with your physical cell size and leave `RENDER_CELL` unset. See [terminal output](../../README.md#terminal-output) for a measurement example.

Use the regular command when automatic detection works. A manual override stays fixed if you change the terminal font size.

The workspace resolves `render.blood` from this checkout. Rebuild after changing the engine. The sample works in memory. Quitting discards edits. Code view describes the diagram and omits manual positions and executable workflow steps. The sample never invokes the Braki CLI.

## Explore the lighting

Move over **Ready to ship?** to follow its five connections. Lights travel along the rounded paths and the other wires fade over 460 ms. Move across the same block to see the reflected light shift. Hovering a single wire isolates that route. Press **M** or click **Motion** to hold the lighting still. The graph rests when there is no animation or input.

The renderer draws the reflections and bloom procedurally. The local model is independent of Braki's workflow runner. The sample uses the same R and D edit shortcuts as the Blood CLI.

If moving lights leave artifacts on a terminal with limited image layering, try `RENDER_FULL_FRAMES=1 ./braki`. This keeps the same effects and transmits a full image each time.

## Try an edit

1. Click **Review code**, press Enter, type a new name and press Enter again.
2. Choose **Note** from the sidebar and click the canvas to place it.
3. With the note selected, press **C** and click another block to connect them. Repeat the same directed connection to remove it.
4. Press **T** to inspect the diagram and **T** again to return.

| Action | Controls |
| --- | --- |
| Select and move | Drag a block, or Tab to select and use the arrow keys |
| Add | Choose a block or press 1–8, then click to place or press Enter for the canvas center |
| Connect | Click the + on a hovered block or press C, then choose a target with the pointer or Tab and Enter |
| Rename | R or Enter to replace the selected label, Backspace to correct, Enter to apply |
| Delete | Delete, Backspace, D or X removes the selected block and attached links |
| Pan | Drag empty space, or H to pan anywhere and V to select |
| Zoom | Wheel at the pointer, + or - at the center, or click the percentage for 100% |
| Navigate | F to fit, click the minimap to recenter |
| Code | T to switch views, wheel or up/down to scroll |
| Cancel or quit | Esc cancels, Q quits outside text entry, Ctrl-C exits at any time |

Labels support up to 24 Unicode scalars. The editor excludes brackets, the vertical bar, double quotes and backslashes to keep labels inside one Braki field. Connectors follow simple orthogonal paths and can cross other blocks.

## Development

- [Graph](src/graph.blood) owns the blocks, connections and camera.
- [Input](src/input.blood) handles editing and hit testing.
- [Drawing](src/drawing.blood) paints the glass cards, icons and routed wires.
- [Routes](src/routes.blood) uses one path for drawing, hit testing and animated lights.
- [Motion](src/motion.blood) uses the renderer to tween hover transitions and cache stationary pixels.
- [Editor](src/editor.blood) draws the workspace and generates the code view.

Run `blood test` for the workspace tests. After building, `python3 smoke.py` checks the actual terminal stream, mouse input, idle behavior, resizing and terminal cleanup using only the Python standard library.

Compare `python3 smoke.py` and `python3 smoke.py --full` after a release build. Both measure a one-second hover on the decision node after the transition, at 2015 × 1131. The numbers describe bytes and frames submitted through a Linux PTY. Display refresh and terminal composition are outside the measurement.

[App.run](src/main.blood) delivers typed events to the editor. The shared [default font](../../OFL.txt) includes Latin-1, ASCII and selected symbols. Other characters use a question mark. See [text rendering](../../README.md#text) for custom fonts.
