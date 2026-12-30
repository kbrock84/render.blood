# render.blood

A real-time renderer for interactive terminal applications written in Blood, with optional GPU acceleration and a CPU fallback. Draw to an RGB canvas, shade a scalar field, or rasterize 3D triangles. The runtime handles keyboard and mouse events, resizing and frame delivery through Kitty graphics, SIXEL or ANSI half-blocks.

[Architecture and flow diagrams](docs/diagrams/README.md)

<details>
<summary>View the architecture in Braki</summary>

[![Architecture and data flow](docs/diagrams/architecture.braki.svg)](docs/diagrams/architecture.braki)

</details>

## Examples

### [Interactive liquid](examples/liquid)

Drag to stretch and throw the drops. Press `x` to slice through them or `m` to see the particle simulation underneath.

[![A slash splits the floating liquid into smaller drops and sends out a spray](docs/media/liquid.webp)](examples/liquid)

### [Braki graph editor](examples/braki)

Hover over a block to light up its connections. Drag a block to reroute the wires, or switch to Code to inspect the diagram.

[![Connected blocks light up as the pointer moves, then the Run tests block moves with its wires](docs/media/braki.webp)](examples/braki)

### Running the examples

From the repository root on Linux or WSL, run either command. For the sharpest text, use Kitty or Ghostty.

```sh
blood pkg fetch && (cd examples/liquid && blood build --release -o liquid && ./liquid)
blood pkg fetch && (cd examples/braki && blood build --release -o braki && ./braki)
```

Every example uses the renderer in this checkout. Run `blood pkg fetch` once at the repository root, then rebuild the example after pulling or editing the library.

When adding an example, register its directory in [workspace.blood](workspace.blood) and use `source: .Path { path: "../.." }` for `render.blood`, as in [the liquid manifest](examples/liquid/package.blood). All examples share the workspace toolchain and root lockfile.

## Terminal output

The current checkout detects the output protocol for both examples and the `App` runtime. The published `0.1.0-alpha` tag still uses Kitty graphics only.

| `RENDER_PROTOCOL` | Output | When to use it |
| --- | --- | --- |
| `auto` (default) | Probe for Kitty graphics and SIXEL, then fall back to ANSI | Start here, including over SSH |
| `kitty` | [Kitty graphics](https://sw.kovidgoyal.net/kitty/graphics-protocol/) with RGB frames and optional transparent updates | Kitty, Ghostty and compatible terminals |
| `sixel` | Full pixel frames with up to 256 adaptive colors per frame | Windows Terminal with SIXEL support, including WSL |
| `ansi` | Native terminal labels over true-color Unicode half-blocks | Alacritty and text terminals |

From the repository root after building, try

```sh
RENDER_DEBUG=1 ./examples/liquid/liquid
RENDER_PROTOCOL=sixel ./examples/braki/braki
RENDER_PROTOCOL=kitty RENDER_FULL_FRAMES=1 ./examples/braki/braki
```

`RENDER_DEBUG=1` reports the output protocol, canvas dimensions and cell size on exit. In GPU-enabled apps it also enables the device and batch diagnostics. `RENDER_BACKEND=cpu` controls computation independently of the terminal protocol.

Auto mode sends a one-pixel Kitty query followed by a primary device attributes request. A successful Kitty reply wins. Otherwise the runtime checks for SIXEL feature 4. With no reply after 200 ms it starts in ANSI mode. If a multiplexer filters replies but passes graphics, force the protocol. This skips the capability probe and still allows cell-size queries.

SIXEL needs accurate cell dimensions to keep pixels and pointer input aligned. If the terminal supplies neither cell nor window pixel dimensions, the runtime uses ANSI until a measurement arrives. Set `RENDER_CELL=10x20` for cells measuring 10 pixels wide by 20 pixels tall. Oversized SIXEL scenes use a smaller centered viewport. At the bottom screen edge, the last partial band may be cropped by up to five pixels to prevent scrolling.

Windows Terminal [reports virtual SIXEL pixels](https://github.com/microsoft/terminal/blob/main/src/terminal/adapter/adaptDispatch.cpp#L3291-L3300). If the picture looks stretched, set `RENDER_DISPLAY_CELL` to the physical width and height of a character in screen pixels. Divide the text area's pixel dimensions (excluding padding and tabs) by its columns and rows. For example, 1694 × 1088 pixels over 121 × 34 cells gives `RENDER_DISPLAY_CELL=14x32 ./examples/braki/braki`. This changes the layout aspect while preserving the reported wire size. Recalibrate after changing fonts or zoom.

SIXEL gradients can show color bands. ANSI uses the terminal font for `Canvas.label` and `Canvas.text_box` and samples the underlying RGB artwork at two vertical samples per cell. Braki uses the same graph and input handlers with native box outlines, connectors and arrows. Wider terminals leave more room for long names. Unsupported control, wide and combining characters become `?` to keep columns aligned.

For custom ANSI details, `canvas.cells.cols` and `canvas.cells.rows` give the fitted grid size (zero in pixel modes). Map logical coordinates with `canvas.cell_position(point)` and write a single glyph with `canvas.cells.put(column,row,codepoint,color)`. Opaque panels and the background clear covered glyphs. The text layer is otherwise composited above the sampled artwork.

## GPU acceleration

Liquid and Braki automatically try an offscreen OpenGL 4.3 compute context through EGL on Linux and WSL. Liquid accelerates density, surface normals and lighting, including spray after a cut. Braki batches the visible glass panels, reflections, rims and bloom into one readback. Physics, text, wire animation, compositing and terminal transmission still run on the CPU.

[Blood](src/driver.blood) selects the backend, sizes buffers, prepares uniforms, schedules compute passes and handles fallback. The [native bridge](gpu/backend.c) loads EGL and OpenGL at runtime and keeps driver handles and mapped pointers private. The host application needs no `std.Unsafe` grant.

If the calling thread already has a current EGL context, the renderer leaves it bound and uses the CPU. Missing drivers, software rasterizers and shader failures also select the CPU. A failed dispatch or readback immediately releases the private context and buffers. The app repaints the affected work on the CPU and stays there for the session.

The terminal host owns each GPU session, so replacing the canvas or disabling compute in a callback still releases the private context at exit. On Linux the EGL loader stays resident for the lifetime of the process so later sessions reuse the shared display. If another client takes over the thread, shutdown preserves its context and selected graphics API.

From the repository root after building, try

```sh
RENDER_GPU_DEBUG=1 ./examples/liquid/liquid
RENDER_BACKEND=cpu ./examples/braki/braki
```

Both settings work with either example. Debug mode prints the selected device to stderr at startup and counts completed GPU batches at exit. On WSL with Mesa D3D12, you can select an adapter by name, for example `MESA_D3D12_DEFAULT_ADAPTER_NAME=5500`.

## Install

Tested on Linux under WSL with Blood 0.0.28. For an interactive application, add these fields to the root `Package` in `package.blood`. Merge the grant into any existing list and keep any existing FFI declaration. The host uses `std.os.Libc`, and Blood requires a separate grant for the transitive `terminal` dependency.

```blood
ffi: .Some { value: Ffi {} }
grants: [Grant { via: ["render.blood", "terminal"], source: .Blood, caps: [.Env], allow_ffi: true }]
```

Install a [tagged development build](https://github.com/kbrock84/render.blood/tags) from your application directory.

```sh
blood pkg add github:kbrock84/render.blood@v0.1.1-dev --caps=Env --caps=Tty --caps=Stdio --allow-ffi
```

Use the `render.blood` namespace. The interactive host needs `std.sys.Tty`, `std.os.Libc`, `std.sys.Stdio` and `std.sys.Env`. See [terminal output](#terminal-output) for the differences between this checkout and the tagged release.

## Your first application

This complete `client.main` draws a label. Click to change its color or press Escape to quit. The app owns its state and the runtime owns the terminal.

```blood
namespace client

pub struct Demo { font: render.blood.OutlineFont, active: bool = false }

impl render.blood.Application for Demo {
    fn event(mut s: Self, input: render.blood.Event) -> render.blood.Action {
        if input is .Key { key: .Escape, .. } { return .Quit }
        if input is .Pointer { kind: .Down, .. } {
            s.active = !s.active
            return .Redraw
        }
        .Ignore
    }

    fn draw(mut s: Self, mut c: render.blood.Canvas) {
        c.background(0x090b11)
        let color = if s.active { 0x54e4bb } else { 0xb69aff }
        let box = render.blood.rect(0.0, 0.0, 640.0, 360.0)
        c.text_box(s.font, box, "Click to toggle", render.blood.TextStyle {
            align: .Center, height: 32.0, color
        })
    }
}

pub fn main() -> u8 needs { std.sys.Tty, std.os.Libc, std.sys.Stdio, std.sys.Env } {
    let app = render.blood.App { width: 640, height: 360 }
    let demo = Demo { font: render.blood.default_font() }
    app.run(mut demo) ?? return 1
    0
}
```

Choose a host according to how your scene changes.

| Use case | Implement | Start | Behavior |
| --- | --- | --- | --- |
| [Editor](examples/braki/src/main.blood) | `Application` | `app.run_auto(mut editor, prepare_cards)` | Fits logical coordinates to terminal pixels. Sleeps between redraws. |
| [Simulation](examples/liquid/src/liquid.blood) | `Simulation` | `app.play_auto(mut liquid, prepare_liquid)` | Fixed raster, 120 updates and up to 30 presentations per second. |

Both hosts call `draw` and `event`. Simulation adds `advance(dt)` with seconds per step and `status(compact)` returning `Status { title, controls, details }`. Use trusted status strings because the host writes them to the terminal. The simulation host reserves P for pause and Q or Escape for quit. Both hosts reserve Ctrl-C.

### Input

[Event](src/app.blood) carries a `Key`, `Pointer` or `Resize`. Return `.Ignore` to leave the current schedule alone, `.Redraw` to request a frame, or `.Quit` to exit. The initial frame and resizes draw automatically. Pointer coordinates use the same logical space as the drawing commands. Resize reports the actual pixel dimensions before drawing.

Use `.Char(value)` for a Unicode scalar and named keys such as `.Left` and `.Escape` for navigation. Key and pointer events carry modifier flags. Key repeats are marked when reported by the terminal. Pointer events distinguish moves, drags, button presses and releases, scrolling and leaving the window.

### Animation

`c.tween(start_ns, 460)` returns progress from 0 to 1 over 460 milliseconds and requests subsequent frames while active. Save `c.frame_ns` once at the start. Pass `.Linear` as the third argument for constant speed. To keep a continuous effect running, set `c.animate = true` on each frame.

For expensive backgrounds, call `c.cached(state, paint, dirty, progress)` once before drawing transient effects. Your paint function draws the current background when its last argument is false and the destination when true. Set `dirty` on content changes or a restarted transition. The canvas detects raster changes, caches the endpoints and blends the changed channels. Omit progress for a static background. See [Braki motion](examples/braki/src/motion.blood) for an example.

### Text

Create `render.blood.default_font()` once and reuse it. `Canvas.label` draws at a point. `Canvas.text_box` clips to a rectangle and accepts a `TextStyle` with `height`, `color`, `align` and `wrap`. Single lines are vertically centered. Wrapping starts at the top, respects line breaks and splits long words at scalar boundaries.

The bundled [Lato Bold subset](OFL.txt) covers printable ASCII, Latin-1 and selected punctuation and arrows. Each missing Unicode scalar uses a single question mark. Text is laid out left to right without complex-script shaping or bidirectional reordering.

To embed a custom TrueType font with quadratic outlines, install fontTools and run [the generator](tools/atlas.py) from the renderer checkout. Supply an output file in your own package, select its namespace and include any extra characters you need. Distribute the appropriate license with your font.

```sh
python3 tools/atlas.py --font /path/to/font.ttf --namespace client --name custom_font --extra "éΩ→" --output /path/to/client/src/font.blood
```

Run `python3 tools/atlas.py` with Debian's `fonts-lato` installed to regenerate the bundled font. The generated Blood source has no runtime font or Python dependency.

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
| [Terminal output](src/output.blood) | Protocol detection, viewport limits and ANSI half-blocks |
| [SIXEL](src/sixel.blood) | Adaptive palette, six-row bands and run-length compression |
| [Kitty transport](src/kitty.blood) | Compressed RGB base frames and cell-aligned RGBA updates |

## Lower-level scene APIs

Use these entry points when you already own a canvas or implement the original scene interfaces.

### Run a scene

Implement [`GraphicScene`](src/scene.blood) on your application state. Advance the simulation in `advance_scene`, draw into the canvas in `draw_scene`, and handle input in `pointer_scene` and `key_scene`. Supply short trusted labels for the title, controls and details callbacks. The host writes those strings to the terminal directly.

Call `render.blood.run_graphics(mut scene, mut canvas)?` from a function that can propagate `std.sys.IoError`. The runtime targets 120 simulation steps and 30 presentations per second. Output is synchronous, so actual throughput depends on the terminal and canvas size. Press `p` to pause or resume and `q`, Escape or Ctrl-C to leave.

### Build an editor

Implement [`UiScene`](src/ui.blood) and call `render.blood.run_ui(mut scene, mut canvas)?` with the same capabilities as `run_graphics`. The UI fills the fitted viewport without a framework header or footer. It draws on startup, resize and key input. Return `true` from `pointer_ui` when the pointer changed something visible. Return `true` from `key_ui` to exit. Ctrl-C is reserved for exit, so text fields can handle keys like `p`, `q` and Escape themselves.

Set `canvas.animate = true` in `draw_ui` to request another frame, up to 60 per second. The flag resets before each draw. Use the monotonic `canvas.frame_ns` timestamp to drive motion at the same speed across different terminal refresh rates. Leave the flag clear when the animation ends. The separate `run_graphics` host keeps its 30 Hz presentation schedule.

To reduce Kitty graphics traffic during animation, set `canvas.patch` to a rectangle covering **all** changes relative to the retained full frame, including previously lit pixels. Redraw the canvas as usual. The runtime rounds the rectangle out to cell boundaries and sends changed pixels as one transparent overlay. Leave the rectangle empty to replace the base when a scene changes. Large regions and fractional-cell rasters automatically use full frames. Set `RENDER_FULL_FRAMES=1` to disable overlays.

For multiple regions, `canvas.damage(rect)` extends the current patch. Include both old and new positions of moving objects. See the [wire animation](examples/braki/src/routes.blood).

The [UI drawing helpers](src/widgets.blood) use logical canvas coordinates. Reuse a `Rect` for `panel` and `contains`, draw connections with `elbow` and `arrowhead`, and use `View2D.screen` and `View2D.world` to map drawing and input through the same positive zoom and offset. `zoom_at` keeps a point fixed during zoom.

`run_ui` keeps your canvas's logical dimensions and resizes its RGB buffer to the fitted terminal viewport, up to about 8.3 megapixels. Rebuild any pixel-sized caches when the raster changes. The runtime uses terminal pixel dimensions, then asks for cell or text-area dimensions if the PTY omits them. With no report it assumes cells twice as tall as wide and uses a double-density raster. Set `RENDER_CELL=13x29` to override detection for a 13-pixel-wide, 29-pixel-tall cell. `run_graphics` retains the fixed raster for animations.

## Accelerating a scene

`App.run` and `App.play` keep their CPU behavior. For automatic device selection, supply a preparation callback inside the native service scope, as in [Braki](examples/braki/src/main.blood).

```blood
provide { render.blood.Gpu } {
    app.run_auto(mut board, prepare_cards) ?? return 1
}
```

The runtime calls `prepare(mut scene, mut canvas)` before drawing while acceleration is available. Keep a complete CPU draw path for unsupported work and failed devices.

- **Glass** — Queue each panel with `canvas.prepare_glass(rect, style)`. Call `canvas.glass(rect, style)` in the normal painting order. It composites a matching prepared tile or draws the panel on the CPU. The batch holds up to 128 tiles.
- **Fields** — Use `app.play_auto` and queue a background, threshold and material with `canvas.prepare_field`. Add up to 256 particles with `canvas.field_sample`. If `canvas.compute.field_ready` is false, draw the original field on the CPU. Draw overlays in either case. See [Liquid](examples/liquid/src/liquid.blood).

The field and the glass batch each have an 8,294,400 pixel budget. Larger fields and excess panels use the CPU. The shader sources are embedded so installed apps can run from any directory. After editing `gpu/*.glsl`, run `python3 tools/shaders.py` and commit the regenerated header.

After building both examples on Linux or WSL, run `python3 tools/test_output.py -v` to test protocol negotiation, decode SIXEL frames and compare Braki with the Kitty RGB reference.

Run `python3 tools/check_backend.py` to compare decoded Kitty frames with forced CPU rendering and automatic fallback. Add `--require-gpu` to require successful hardware submissions for both examples. Run `python3 tools/test_backend.py -v` to test EGL coexistence, repeated sessions and GPU verification under optimized Python. The [session probe](tools/session_probe/src/main.blood) opens eight sessions in one process and the test checks thread and file descriptor counts after warmup. The EGL coexistence test uses a C compiler and skips if a surfaceless OpenGL 4.3 context is unavailable.

## Development releases

The [release workflow](.github/workflows/ci.yml) tests the next development version on pull requests and pushes to `main`. Only a successful Linux build of the current `main` tip can commit the version and push its annotated tag. The two updates land together. Reruns skip a superseded commit.

`package.blood` supplies the SemVer base. For example, `0.1.1-dev` becomes `0.1.2-dev` with tag `v0.1.2-dev`. Major and minor changes require an explicit change to the base. Applications pinned to a revision stay on that revision until their dependency is updated.

Each day the workflow checks the Blood compiler and standard packages for patches on the current major, minor and release channel. You can also run **Linux** manually on `main`. A read-only job resolves exact versions and checksums. The Linux library tests must pass before the same changes and the next development tag land together. An empty check leaves the version alone.

[Release diagram](docs/diagrams/dev-release.braki.svg) · Run `bash tools/test-dev-release.sh` to rehearse with a temporary local Git remote.

## Check the library and examples

```sh
blood pkg fetch
blood check
blood test
```

Licensed under [Apache 2.0](LICENSE).
