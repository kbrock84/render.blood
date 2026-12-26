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

## Updating diagrams

For each change, review the affected diagram. Update the source when ownership, data flow, behavior or recovery changes. Cover new paths here and link the relevant diagram in the pull request. Describe a proposed integration separately from a working one.

The **Braki diagrams** check publishes a downloadable SVG and its source for each push and pull request. This map counts changed files by directory. Renames count as a removal and an addition. It complements the manually maintained behavior diagrams above.

Regenerate from the repository root with the Blood build of [Braki](https://github.com/kbrock84/braki/blob/main/blood/README.md).

```sh
for f in docs/diagrams/*.braki; do
  braki - --safe -o - < "$f" > "$f.svg" || exit 1
done
```
