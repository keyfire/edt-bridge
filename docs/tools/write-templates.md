---
title: "Write: templates"
description: "Write tools for templates: HTML and text templates, data composition schemas and spreadsheet documents."
sidebar:
  label: "Write: templates"
  order: 7
---

These tools create templates and replace their content: HTML and text templates, data
composition schemas and spreadsheet documents.

Changes need a token and are returned as a plan until `apply=true` is passed; see
[Plan and apply](/tools#plan-and-apply).

| Write tool | What it does |
|------------|--------------|
| `edt_replace_html_template` | Replaces the exact complete source of one existing HTML locale. Preview returns old/new text and hashes. Apply requires `expectedHash`, `force=true`, `apply=true` and a token. Dirty editors, changed locale mappings, stale/read-only resources and malformed UTF-8 refuse the write. Other locales are preserved. When another EDT operation holds the project, for example an infobase update waiting for an answer, apply writes nothing and returns `busy=true`; repeat the call after that operation completes. |
| `edt_add_html_template_language` | Adds a new language page to an existing `HTML_DOCUMENT` template through EDT's live model. Dry-run reports `availableLanguages`, `projectLanguages`, `language`, `resultingLanguages`, `path`, `documentPath`, `resultHash` and planned changes without writing. Apply requires `apply=true` and a token (additive, no `force`), writes literal UTF-8 `text` (default empty), exports `Template.htmldoc` and rereads `availableLanguages` and `sourceHash` while keeping other language files and template metadata intact. Refuses languages already present (use `edt_replace_html_template`), invalid or unconfigured project language codes, non-HTML or missing templates, pre-existing files on disk, dirty editors and read-only or out-of-sync resources. When another EDT operation holds the project, apply writes nothing and returns `busy=true`. |
| `edt_remove_html_template_language` | Removes one existing language page of an `HTML_DOCUMENT` template through EDT's live model. Dry-run reports `availableLanguages`, `language`, `remainingLanguages`, `path`, `documentPath`, `sourceHash` and planned changes without writing. Apply requires `apply=true`, `force=true` and a token; optional `expectedHash` verifies the page did not change. Removes the page from `Template.htmldoc` and deletes its HTML resource file in one operation while keeping other language files and template metadata intact. Refuses removing the last remaining language page, unknown languages, non-HTML or missing templates, dirty editors and read-only or out-of-sync resources. When another EDT operation holds the project, apply writes nothing and returns `busy=true`. |
| `edt_add_template` | Creates a template on a report, external report, data processor or other object: a data composition schema with an empty schema, or with `templateType=SpreadsheetDocument` an empty print form layout; `setMainSchema` makes it the report's main schema, so the client opens the report with the configuration's common report form. `templateType=HTMLDocument` creates an HTML template with one page and `TextDocument` a text template; both take the starting text from `text`. Dry-run by default; apply needs a token, waits until EDT has written the content file and returns its `sourceHash` for the first write. |
| `edt_write_spreadsheet` | Replaces the whole template with the given columns and areas. A template with features the description does not carry is refused unless `dropUnsupported=true`. Preview returns the change and `sourceHash`; apply needs it back as `expectedHash` and a token. |
| `edt_replace_dcs` | Replaces the complete source of a schema template (`DataCompositionSchema`) or a DynamicList attribute's `ListSettings.dcss` (`Settings`, addressed as `<formFqn>.Attribute.<name>`); EDT reloads the file. Preview returns old/new text and hashes; apply requires `expectedHash`, `force=true` and a token. Right after `edt_add_template`, a schema file that EDT has not written yet is awaited up to 15 s. Preview and apply check XML structure and EDT's `DcsResource`/`DcssResource` reader first. A text EDT cannot read is refused with the line and column where its reader stops. For schemas, `problems` also lists a data set without a data source and a settings variant without structure, and `valid` is false while there is an error. After apply, `revalidated` says whether EDT has taken and checked the file. The rest of the platform format is checked by the build, `edt_dump_external_object`. |
| `edt_modify_dcs` | Changes a part of a schema without sending the whole XML. `edits`: `addField` (`dataSet`, `dataPath`, `titleRu`), `addParameter` (`name`, `titleRu`, `type`: String(N), Number(D,F), Date, DateTime, Boolean, StandardPeriod), `addTotalField` (`dataPath`, `expression`, e.g. `Сумма(Остаток)`), `setQuery` (`dataSet`, `query`), `replaceFragment` (`fragment`, `replacement`, optional `replaceAll`: an exact piece of the text `edt_read_dcs` returns, refused when it matches no place or several unless `replaceAll=true`), `setField` (`dataSet`, `dataPath`, `titleRu` and/or `format`, e.g. `ЧДЦ=2`), `removeField` (`dataSet`, `dataPath`), `removeTotalField` (`dataPath`). The rest of the file keeps its bytes; a duplicate is refused. The answer names the changed lines and `resultHash`, not the schema text. Apply takes `expectedHash` = `sourceHash` of `edt_read_dcs` or of the dry-run. The changed schema is checked as `edt_replace_dcs` checks it: a text EDT cannot read is not written, and `problems` lists a data set without a data source and a variant without structure. |

## Creating an HTML or a text template

`edt_add_template` with `templateType=HTMLDocument` (alias `HTMLДокумент`) creates an HTML
template with one page. The page is in the language EDT edits the project in, reported in
`language`. EDT keeps the list of pages in `Template.htmldoc` and each page in a file named
after its language, such as `ru.html`. `TextDocument` (alias `ТекстовыйДокумент`) creates a
text template, whose content is the file `Template.txt`.

`text` is the starting text of the page or of the text template, written exactly as given. It
is empty when omitted, and a schema or a spreadsheet refuses it. After `apply=true`,
`contentPath` names the file. For an HTML template, `sourceHash` is the `expectedHash` of the
first `edt_replace_html_template`. A text template has no tool of its own to change it: its text
is the file that `contentPath` names, and EDT reads it as it is. Other pages of an HTML template
and common templates are not created by this tool.

For example, a help page of a data processor:

```json
{
  "projectName": "Demo",
  "ownerFqn": "DataProcessor.Subscriptions",
  "name": "Help",
  "templateType": "HTMLDocument",
  "text": "<html><body><p>How to fill in the request</p></body></html>"
}
```

## Replacing an HTML template

Read the requested HTML locale before replacing it. The hash covers exact UTF-8 bytes:
a physical BOM is represented by a leading U+FEFF character in `text`. Include that
character to retain the BOM. Line endings and trailing whitespace are written as supplied.
An empty string deliberately empties the locale; omitted text is refused. A no-op writes
nothing. Save affected template editors before replacement.

## Adding or removing an HTML template language page

`edt_add_html_template_language` adds a new language page to an existing `HTML_DOCUMENT`
template. Dry-run (`apply=false`) reports `availableLanguages`, `projectLanguages`, the
target `language`, `resultingLanguages`, the planned `path` and `resultHash` without
writing. With `apply=true`, EDT adds the page to the HTML document model, exports
`Template.htmldoc`, writes the literal UTF-8 `text` (empty by default) to the language's
HTML file and rereads `availableLanguages` and `sourceHash` in one operation. Other
language files and template metadata stay unchanged. Adding a language already present in
the template, a code not configured in the project, an invalid code or a template with
unsaved editors is refused.

`edt_remove_html_template_language` removes one language page from an `HTML_DOCUMENT`
template. Dry-run (`apply=false`) lists the current `availableLanguages`, the target
`language`, the `remainingLanguages`, `sourceHash` and the planned changes to
`Template.htmldoc` and the page file.

With `apply=true` and `force=true`, EDT removes the page from the live HTML document
model, exports `Template.htmldoc` and deletes the language's HTML file in one operation.
Other language files and template metadata stay unchanged. Passing `expectedHash` from
`edt_read_html_template` or from the dry-run prevents deleting a page whose file changed
in the meantime.

The tool refuses to remove the last remaining language page of a template, an unknown
language code, a non-HTML or missing template, or a template with unsaved editors or
read-only files.
