# render.blood

A real-time CPU renderer for interactive terminal applications written in Blood. Draw to an RGB canvas, shade a scalar field, or rasterize 3D triangles. The runtime handles keyboard and mouse events, resizing and frame delivery through the [Kitty graphics protocol](https://sw.kovidgoyal.net/kitty/graphics-protocol/).

Try the [interactive liquid demo](examples/liquid). Drag the floating drops, press `x` to slice through them, or press `m` to see the particles behind the surface.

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
| [Terminal runtime](src/runtime.blood) | Input, resize, frame scheduling and terminal restoration |
| [Kitty transport](src/kitty.blood) | Zlib-compressed RGB frames, chunked base64 and alternating image IDs |

## Run a scene

Implement [`GraphicScene`](src/scene.blood) on your application state. Advance the simulation in `advance_scene`, draw into the canvas in `draw_scene`, and handle input in `pointer_scene` and `key_scene`. Supply short trusted labels for the title, controls and details callbacks. The host writes those strings to the terminal directly.

Call `render.blood.run_graphics(mut scene, mut canvas)?` from a function that can propagate `std.sys.IoError`. The runtime targets 120 simulation steps and 30 presentations per second. Output is synchronous, so actual throughput depends on the terminal and canvas size. Press `p` to pause or resume and `q`, Escape or Ctrl-C to leave.

## Check the library

```sh
blood pkg fetch
blood check
blood test
```

Licensed under [Apache 2.0](LICENSE).
