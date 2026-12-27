---
title: "Read: forms and templates"
description: "Read tools for managed forms, pictures, HTML templates, data composition schemas and spreadsheet templates."
sidebar:
  label: "Read: forms and templates"
  order: 3
---

These tools read managed forms, pictures and templates: HTML, data composition schemas and
spreadsheet documents. Two of them render a form or a spreadsheet template to PNG.

| Tool | What it returns |
|------|-----------------|
| `edt_form_structure` · `edt_form_render` · `edt_picture_export` | Return a managed form's structure, its image, and the content of a configuration picture. The structure includes `autoTitle` and a tree of fields, groups, tables, buttons, and decorations. Items include data bindings, static visible/enabled/readOnly, event handlers (with `callType` on extending handlers), input-field properties, command-to-button links, and conditional appearance. Form attributes, commands, parameters, and handlers are also returned, including `callType` on extending event and command handlers; an attribute lists its own columns in `columns` (a value table, a value tree) and the columns the form adds to its tables in `additionalColumns`, each group with the table's `tablePath`, every column with its name and value type; a command carries its caption in `title`, its tooltip in `toolTip`, and non-default `actionPurpose`, `associatedTable`, `currentRowUse` and `selectedRowsUse`. The form is drawn to PNG the way the 1C client shows it, in the "Version 8.5" or Taxi interface, light or dark theme, any page, with sample data; EDT's form editor preview is still available. For `CommonPicture`, the tool reads `Picture.zip` or a standalone `Picture.svg`. |
| `edt_read_html_template` | Exact UTF-8 source and `sourceHash` for one existing common or nested HTML-template locale. Requires explicit `templateFqn` and `language`; returns available languages and the model-resolved file path. |
| `edt_read_dcs` | Reads the exact source of a data composition schema template (`DataCompositionSchema`) or a DynamicList attribute's `ListSettings.dcss` (`Settings`, addressed as `<formFqn>.Attribute.<name>`) with the path and `sourceHash`. |
| `edt_read_spreadsheet` | Reads a spreadsheet template - a print form layout - as column widths and named row areas of cells: `text`, `parameter` or `template`, with `bold`, `fontSize`, `align`, `border`, `colspan` and `wrap`. The answer is the input of `edt_write_spreadsheet`; `unsupported` names what the file also has and the description does not carry, such as pictures and colors. |
| `edt_spreadsheet_render` | Draws the template to a PNG the way the template editor shows it: column widths, text, `<Parameter>` for a parameter, bold, alignment, borders, merged cells and area names. Needs no platform and no display. |

`edt_form_identifiers` audits the visual IDs of a form without changing it; it is described with
the [form write tools](/tools/write-forms).

## Managed-form preview

`edt_form_render` draws a form the way the 1C client shows it (`engine="client"`, the default). The
bridge lays the form out with EDT's own engine and hands the result over; the `edt-bridge-mcp`
wrapper draws it as an HTML page and saves a PNG made by Chromium. Arguments:

- `interface` – `v85` ("Version 8.5", the default) or `taxi`; `theme` – `light` or `dark`. The
  platform has no dark theme for Taxi, and the call refuses that pair.
- `page` selects a page by name or title. Selecting a nested page also opens its parent pages.
  The response lists the form's pages in `pages`.
- `data` provides the sample data:
  - `title` sets the window title. `pageTitles` maps page names to their displayed titles,
    including counts calculated by the configuration.
  - `values` sets values by item name or data path. Use `2` or `"partial"` for the third state of a
    check box or a "Version 8.5" switch. For selected value tokens, pass an object such as
    `{"items":["First"],"more":2}`.
  - `tables` maps table names to their data. `rows` accepts lists in column order or objects
    keyed by column name. Cells accept the same token format. Use `_level`, `_open` and `_check`
    for tree nodes and marks, `current` for the current row index and `title` for the table caption.
  - `hidden` and `shown` list items whose visibility the form code changes. `disabled` lists
    unavailable fields and commands.
  - `statuses` displays statuses below the header. Each entry has `text` and an optional `picture`
    with the name of a common picture in the configuration, for example
    `{"text":"Active","picture":"ReadyIcon"}`.
  - `messages` sets important messages with `text`, `type` (`info`, `warning`, `success` or
    `error`), the target group name `group`, an optional `title` for a two-line heading block and an
    optional `name` for highlighting. Messages without a group appear below the header.
- `highlights` draws non-shifting rectangular frames, optional numbered callouts and connector
  arrows around named form elements or item groups on the PNG. Pass a list of item names
  (`"ItemName"`) or objects `{"item"?: name, "items"?: [...], "separateFrames"?: false, "color"?:
  "#E53935", "label"?: text, "number"?: 1, "labelPosition"?: "auto", "arrow"?: "auto",
  "calloutOffset"?: [dx, dy], "padding"?: 4}`. `items` encloses all matched elements of a group in
  one rounded frame, or draws separate frames per member (with mini number badges on secondary
  frames) when `separateFrames=true`. `number` (or top-level `autoNumber=true` for sequential
  `1..N` numbering) draws a high-contrast callout badge with a light halo. Top-level
  `calloutStyle` selects `compact` (default two-part pill flush to the frame) or `guide` (rounded
  white card with circular number badge, larger bold caption and whitespace-seeking layout).
  Top-level `calloutArrow` (or per-item `arrow`) adds vector SVG arrows with a light halo: `auto`
  (`curved` for `guide`, `none` for `compact`), `curved` (smooth Bezier), `orthogonal` (90-degree
  elbow), `straight`, or `none`. Top-level `calloutPalette` accepts `single` (default `#E53935`) or
  `distinct` (high-contrast distinct colors per step across frames, arrows and badges; explicit
  `color` takes priority). `labelPosition` accepts `auto` (default, avoids frames, other pills, and
  visible form items) or an explicit corner/side (`top-left`, `top-right`, `bottom-left`,
  `bottom-right`, `top`, `bottom`, `left`, `right`, `inside-top-left`, `inside-top-right`,
  `inside-bottom-left`, `inside-bottom-right`), and `calloutOffset` shifts the callout by `[dx, dy]`
  CSS pixels. The response includes `highlights` (`matched` bounds, `frames` for `separateFrames`,
  and assigned `number` values in CSS pixels, plus `missing` names) and warns about missing items
  or items on another page.
- `cropToForm` crops the PNG to the active form window card without the outer stage margin and
  shadow, recalculating `highlights` coordinates relative to the cropped image (`screenshotCropped`
  and `screenshotCrop` in the response).
- `cropToItems` crops the PNG to specific form elements with surrounding context: `true` crops
  around all matched `highlights` and their callouts (`48 px` margin), a list of item names
  (`["ItemA", "ItemB"]`) crops a clean fragment even without highlight frames, and `{items?,
  padding?}` customizes the context margin (`0..400 px`). Callout layout stays near the cropped
  region and `highlights.matched[]` coordinates are recalculated relative to the cropped image.
- `collapseEmpty` (`true` or `{minHeight?, keepTop?, keepBottom?, tolerance?, maxBands?}`)
  collapses tall homogeneous empty vertical areas (empty table space, blank multiline fields, or
  empty window padding) into a double wavy break line and remaps highlight coordinates before
  drawing frames and callouts. The response adds `collapsedBands`.
- `density` – `auto` (the form's own scale variant), `normal` or `compact`. The client may also
  choose compact for a form whose scale variant is Auto; that choice is made by the server and is
  not in the form, so pass `density="compact"` for such a form.
- `width` sets the window width and `height` sets the window height in "Version 8.5" or minimum
  height in Taxi, in pixels before scaling. The window is sized to its contents by default.
- `screen` sets a desktop screen profile, for example `"1920x1080"` (or `"desktop"`), subtracting
  the 1C main-window chrome (left section panel and top shell bar) to size the form window;
  explicit `width` or `height` override the corresponding axis.
- `scale` sets the PNG scale in percent, 150 by default. The HTML file is saved next to the PNG
  at `outPath`.

In `engine="client"`, the response includes a `layout` object with measured scroll and table
metrics from the rendered DOM: `windowWidth`, `windowHeight`, `viewportWidth`, `viewportHeight`,
`contentWidth`, `contentHeight`, `formVerticalScroll`, `formHorizontalScroll` (plus `screen`,
`screenWidth`, `screenHeight` when `screen` is passed) and a `tables` array. Each visible table
reports `name`, `horizontalScroll`, `visibleRows` (count of fully visible data rows),
`renderedRows`, `clientWidth`, `contentWidth` and `rowHeight`.

Titles are in the language of the configuration, including standard attributes and standard
commands, with the synonyms the configuration gives them. Command bars show what the platform puts
into them (`autoCommandBar`), the rest goes to the "more" menu. Icons and fonts are the web
client's own: the drawing reads them from the 1C:Enterprise 8.5 installation on this machine
(`platformPath` or `EDT_BRIDGE_PLATFORM` choose one) and keeps them in the user cache; they are not
part of EDT-Bridge. Without a platform the form is drawn with system fonts and plain marks, and
`warnings` says so. `warnings` also names element kinds the drawing has no look for yet and `data`
keys that matched nothing. The PNG needs the `web` extra (`pipx inject edt-bridge-mcp playwright`,
then `playwright install chromium`).

Sizes and colors of the drawing were measured on the 8.5.1 web client. A window the client opens
smaller than the form scrolls; the drawing shows the whole form. Elements the form code adds or
fills when it opens are data: pass them in `data`. The wrapper reads the form module and names in
`warnings` what the code decides: elements it adds at runtime, a layout that differs by interface
variant, items whose visibility or choice from a list it sets. A read-only field has no drop-down
or calendar button, and an editable date field gets a calendar.

To save a screenshot in the "Version 8.5" interface, specify the name of an open EDT project and
the fully qualified name of the form. In PowerShell, pass the arguments in a JSON file.

```powershell
$argumentsFile = Join-Path $env:TEMP 'edt-form-render.json'
$arguments = @{
    projectName = 'Demo'
    formFqn     = 'Catalog.Products.Form.ItemForm'
    interface   = 'v85'
    theme       = 'light'
    outPath     = Join-Path $env:TEMP 'product-form.png'
}
$arguments | ConvertTo-Json | Set-Content -LiteralPath $argumentsFile -Encoding UTF8
edt-bridge-mcp call edt_form_render --json-file $argumentsFile
```

The command saves `product-form.png` and `product-form.html` in the temporary directory and
returns their paths in `pngPath` and `htmlPath`.

`engine="edt"` returns EDT's form editor preview on 1C:EDT 2026.2 and earlier; `variant`,
`density`, `ratio`, `width` and `height` apply to it. It uses the native EDT buffered renderer for
`TAXI` and `VERSION8_5`. Enable native rendering and buffered image capture with the JVM options
`-DnativeFormLayoutRender=true` and `-DnativeFormBufferedLayoutRender=true`. 1C:EDT 2027.1 removed
the buffered offscreen renderer, so on 2027.1 and newer use `engine="client"` (the default in
`edt-bridge-mcp`) or `edt_test_form`. Headless EDT with GTK also needs a working graphical
session, for example an X server provided by Xvfb.
When passing extra JVM options to the GUI launcher `1cedt`, use `--launcher.appendVmargs`
to preserve the arguments from the product INI file.

Use `ok=true`, `pngPath` and a positive `fileBytes` to verify that the call produced an image.
The result's `diagnostics` can report the SWT platform, display initialization, renderer settings
and render stage. If EDT returns no image, see `.metadata/.log` in the EDT workspace or use the
form preview in GUI EDT. Native worker crashes can also produce `hs_err_pid*.log` in the EDT
working directory.

With EDT 2026.2.2 and platform 8.5.1.1529, Windows headless EDT with SWT win32 produced PNGs
for both variants. In the tested Linux GTK/Xvfb profile, both GUI and headless EDT reached a
native SCom worker that crashed during initialization. That profile did not produce a preview.
`edt-bridge-mcp test-form` runs the main form of a compiled EPF or ERF, or a document/catalog
form selected by an internal navigation link, in an explicitly selected file test infobase.
JSON scenarios check field presentations, spreadsheet contents, and message counts; `reopen`
checks the same target in a new session. See [native form checks](https://docs.keyfire.ru/edt-bridge/native-forms/) for
environment preparation, examples, and limits.
