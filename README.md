# render.blood

A real-time CPU renderer for interactive terminal applications written in Blood. Draw to an RGB canvas, shade a scalar field, or rasterize 3D triangles. The runtime handles keyboard and mouse events, resizing and frame delivery through the [Kitty graphics protocol](https://sw.kovidgoyal.net/kitty/graphics-protocol/).

## Examples

- [Braki graph editor](examples/braki) lets you move and connect blocks, rename them, and inspect the generated diagram.
- Try the [interactive liquid demo](examples/liquid). Drag the floating drops, press `x` to slice through them, or press `m` to see the particles behind the surface.

Every example uses the renderer in this checkout. Run `blood pkg fetch` once at the repository root, then rebuild the example after pulling or editing the library.

When adding an example, register its directory in [workspace.blood](workspace.blood) and use `source: .Path { path: "../.." }` for `render.blood`, as in [the liquid manifest](examples/liquid/package.blood). All examples share the workspace toolchain and root lockfile.

## Install

Tested on Linux under WSL with Blood 0.0.19. For an interactive application, add these fields to the root `Package` in `package.blood`. Merge the grant into any existing list and keep any existing FFI declaration. The host uses `std.os.Libc`, and Blood requires a separate grant for the transitive `terminal` dependency.

```blood
ffi: .Some { value: Ffi {} }
grants: [Grant { via: ["render.blood", "terminal"], caps: [.Env], allow_ffi: true }]
```

Then run

```sh
blood pkg add https://github.com/kbrock84/render.blood.git --name=render.blood --branch=main --caps=Env --caps=Tty --caps=Stdio --allow-ffi
```

Use the `render.blood` namespace. The interactive host needs `std.sys.Tty`, `std.os.Libc`, `std.sys.Stdio` and `std.sys.Env`. Use a terminal that passes Kitty graphics commands directly to the renderer. The runtime sends images without probing for support.

## Draw

```blood
let canvas = render.blood.Canvas.create(768, 384, 768.0)
canvas.background(0x090b11)
let center = render.blood.xy(384.0, 192.0)
canvas.disc(center, 42.0, 0xd71c38, 1.0)
canvas.ring(center, 56.0, 1.5, 0xffc7bc, 0.85)
```

The first two arguments to `Canvas.create` are the pixel dimensions. The third sets the logical width. Use positive dimensions. Drawing commands use logical coordinates with the origin at the top left. Individual pixels use raster indices.

| Module | Public API |
| --- | --- |
| [Canvas](src/canvas.blood) | RGB pixels, alpha blending, clipped strokes, discs and rings |
| [Fields](src/field.blood) | Scalar fields, directional stretching, reconstructed normals and surface lighting |
| [Meshes](src/mesh.blood) | Perspective projection, near-plane clipping and depth-tested triangles |
| [Scenes](src/scene.blood) | Scene callbacks, fixed updates and viewport mapping |
| [Glass](src/glass.blood) | Tinted surfaces, specular reflections, edge bloom and radial lights |
| [Paths](src/path.blood) | Rounded polylines, distance sampling and hit testing |
| [Terminal runtime](src/runtime.blood) | Input, resize, frame scheduling and terminal restoration |
| [Kitty transport](src/kitty.blood) | Compressed RGB base frames and cell-aligned RGBA updates |

## Run a scene

Implement [`GraphicScene`](src/scene.blood) on your application state. Advance the simulation in `advance_scene`, draw into the canvas in `draw_scene`, and handle input in `pointer_scene` and `key_scene`. Supply short trusted labels for the title, controls and details callbacks. The host writes those strings to the terminal directly.

Call `render.blood.run_graphics(mut scene, mut canvas)?` from a function that can propagate `std.sys.IoError`. The runtime targets 120 simulation steps and 30 presentations per second. Output is synchronous, so actual throughput depends on the terminal and canvas size. Press `p` to pause or resume and `q`, Escape or Ctrl-C to leave.

## Build an editor

Implement [`UiScene`](src/ui.blood) and call `render.blood.run_ui(mut scene, mut canvas)?` with the same capabilities as `run_graphics`. The UI fills the fitted viewport without a framework header or footer. It draws on startup, resize and key input. Return `true` from `pointer_ui` when the pointer changed something visible. Return `true` from `key_ui` to exit. Ctrl-C is reserved for exit, so text fields can handle keys like `p`, `q` and Escape themselves.

Set `canvas.animate = true` in `draw_ui` to request another frame, up to 60 per second. The flag resets before each draw. Use the monotonic `canvas.frame_ns` timestamp to drive motion at the same speed across different terminal refresh rates. Leave the flag clear when the animation ends. The separate `run_graphics` host keeps its 30 Hz presentation schedule.

To reduce traffic during animation, set `canvas.patch` to a rectangle covering **all** changes relative to the retained full frame, including previously lit pixels. Redraw the canvas as usual. The runtime rounds the rectangle out to cell boundaries and sends changed pixels as one transparent overlay. Leave the rectangle empty to replace the base when a scene changes. Large regions and fractional-cell rasters automatically use full frames. Set `RENDER_FULL_FRAMES=1` to disable overlays.

The [UI drawing helpers](src/widgets.blood) use logical canvas coordinates. Reuse a `Rect` for `panel` and `contains`, draw connections with `elbow` and `arrowhead`, and use `View2D.screen` and `View2D.world` to map drawing and input through the same positive zoom and offset. `zoom_at` keeps a point fixed during zoom.

`run_ui` keeps your canvas's logical dimensions and resizes its RGB buffer to the fitted terminal viewport, up to about 8.3 megapixels. Rebuild any pixel-sized caches when the raster changes. The runtime uses terminal pixel dimensions, then asks for cell or text-area dimensions if the PTY omits them. With no report it assumes cells twice as tall as wide and uses a double-density raster. Set `RENDER_CELL=13x29` to override detection for a 13-pixel-wide, 29-pixel-tall cell. `run_graphics` retains the fixed raster for animations.

[`Canvas.label` and `OutlineFont.measure`](src/text.blood) take a line height in logical units. Supply closed contours and an advance per printable ASCII glyph, in byte order from space through tilde. Each edge uses the same units as the font height, with y increasing downwards. Fill uses the even-odd rule. Other bytes use the question mark glyph. The [example font loader](examples/braki/src/font.blood) shows how to embed outlines without a system font dependency.

## Check the library and examples

```sh
blood pkg fetch
blood check
blood test
```

Licensed under [Apache 2.0](LICENSE).
