# render.blood diagrams

Select a diagram to open its editable Braki source. Each full-size SVG is also available separately.

## Frame pipeline

A device failure sends the frame through the CPU draw callback. Applications keep the same scene and input model.

[![An interactive scene draws to an RGB canvas. Optional GPU work falls back to software before the runtime sends the frame to the terminal.](architecture.braki.svg)](architecture.braki)

[Full-size SVG](architecture.braki.svg)

## Choosing terminal output

The [protocol selection change](https://github.com/kbrock84/render.blood/pull/6) adds SIXEL and ANSI. [Native ANSI labels](https://github.com/kbrock84/render.blood/pull/7) use cell boundaries to keep wrapped rows separate.

[![Kitty uses pixel updates, SIXEL sends a palette frame, and ANSI combines half blocks with cell-aligned text.](protocols.braki.svg)](protocols.braki)

[Full-size SVG](protocols.braki.svg)

For scaled sprites, use `stream.present(canvas, viewport, true)`. The renderer adds one source pixel on each side before rounding to whole cells. This covers neighboring pixels affected by scaling and fills gaps inside the patch. When the expanded patch covers more than half the viewport, the renderer sends a new base image. Sparse transparency remains the default for other scenes.

## Embedding SIXEL in an editor

The host owns the terminal. Pass a completed device attributes event to `supports_sixel`, then call `SixelStream.encode` with the canvas, viewport, measured cell width and height, and terminal row count. On success, save the cursor, write `stream.packet` and restore the cursor. If encoding returns false the packet is empty. Repaint the covered cells when moving or hiding an image.

To keep type sharp when a terminal scales SIXEL images, enable `canvas.native_labels(view.cols, view.rows)` before drawing. Put `label` or `text_box` over solid fills. The encoder writes the artwork first, then replaces just the labeled cells with terminal text. Use the same grid dimensions at encode time. Clear the canvas with `background` before each redraw. Native labels stay enabled across frames. Call `canvas.bitmap_labels()` before repainting the same canvas for Kitty or bitmap-only SIXEL.

Use `tty_cell(size)` for PTY dimensions, `reported_cell(reply, cols, rows)` for a complete CSI 16 t or 14 t reply, and `cell_override(text)` for an explicit size. An unavailable measurement gives `(0, 0)`. Windows Terminal reports virtual pixels even when the physical cells are taller.

For a vector drawing, call `sixel_layout_cell(wire, display)` with the protocol measurement and the physical cell size (for example, from `RENDER_DISPLAY_CELL`). Multiply the result by the viewport dimensions and round to size the canvas. Keep the original wire cell dimensions for `encode` and pass `true` as the last argument to filter rows at matching width. Leave that argument out for nearest-neighbor pixel art.

The bottom edge of the terminal only fits complete SIXEL bands of six pixels. Bitmap frames can lose up to five pixels there. With native labels, `encode` rejects a cropped frame so that subsequent images can always cover the previous text. Leave a footer row or choose a height divisible by six.

[![The editor detects SIXEL and places an encoded canvas in its own terminal grid.](embedded.braki.svg)](embedded.braki)

## Updating diagrams

For each change, review the affected diagram. Update the source when ownership, data flow, behavior or recovery changes. Cover new paths here and link the relevant diagram in the pull request. Describe a proposed integration separately from a working one.

The **Braki diagrams** check publishes a downloadable SVG and its source for each push and pull request. This map counts changed files by directory. Renames count as a removal and an addition. It complements the manually maintained behavior diagrams above.

Regenerate from the repository root with the Blood build of [Braki](https://github.com/kbrock84/braki/blob/main/blood/README.md).

```sh
for f in docs/diagrams/*.braki; do
  braki - --safe -o - < "$f" > "$f.svg" || exit 1
done
```

## Development releases

[![Candidate builds test the next patch. Only a successful build of the current main commit can update the version and tag.](dev-release.braki.svg)](dev-release.braki)

[Full-size SVG](dev-release.braki.svg)
