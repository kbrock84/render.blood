# Interactive liquid

Drag through the floating drops and release to throw them. Press `x` to cut through the liquid at the cursor. Press `m` to see how the particles move and pull each other back together.

## Run

Use Blood 0.0.19 on Linux or WSL in a terminal that supports the Kitty graphics protocol. The demo needs at least 36 columns and 12 rows. From the repository root, run

```sh
cd examples/liquid
blood pkg fetch
blood build --release -o liquid
./liquid
```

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

[main.blood](src/main.blood) creates a 768 × 384 canvas and starts the renderer. [physics.blood](src/physics.blood) updates 100 particles using pressure, cohesion and viscosity. [liquid.blood](src/liquid.blood) implements `GraphicScene`, handles input and shades the particles as a continuous surface.

The example is a separate Blood package pinned to a published revision of `render.blood`. Local changes to the library do not affect this build. Run `blood test` here to check the scene controls and simulation without opening a graphics terminal.
