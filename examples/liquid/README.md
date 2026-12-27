# Interactive liquid

Drag through the floating drops and release to throw them. Press `x` to cut through the liquid at the cursor. Press `m` to see how the particles move and pull each other back together.

## Run

Use Blood 0.0.20 on Linux or WSL. The runtime selects Kitty graphics, SIXEL or a lower-resolution ANSI preview. See [terminal output](../../README.md#terminal-output) for overrides. The demo needs at least 36 columns and 12 rows. From the repository root, run

```sh
blood pkg fetch
cd examples/liquid
blood build --release -o liquid
./liquid
```

The surface and spray use GPU compute when available. The demo falls back to the CPU automatically. Run `RENDER_GPU_DEBUG=1 ./liquid` to see the selected device or `RENDER_BACKEND=cpu ./liquid` to force CPU rendering.

| Input | Action |
| --- | --- |
| Left drag | Pull and throw nearby drops |
| Arrows or WASD | Move the cursor |
| F | Grab or release at the cursor |
| X | Slice |
| Space or right click | Burst |
| G | Toggle gravity |
| M | Switch between liquid and particle views |
| P | Pause or resume |
| R | Reset the simulation |
| Q or Esc | Quit |

## How it works

[main.blood](src/main.blood) uses `App.play_auto` with a fixed 768 × 384 raster. [physics.blood](src/physics.blood) updates 100 particles using pressure, cohesion and viscosity. [liquid.blood](src/liquid.blood) implements `Simulation`, handles input and shades the particles as a continuous surface.

This example builds against the renderer in this checkout. Rebuild after editing the engine. Run `blood test` from the repository root to check both examples and the renderer without a graphics terminal.
