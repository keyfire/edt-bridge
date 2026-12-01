# Predefined Data Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose EDT predefined items over MCP — get/add/set — via three tools backed by a new `PredefinedGateway`, plus a bounded predefined summary in `edt_metadata_details`.

**Architecture:** Approach A from the approved design: thin tool classes → one new gateway in `...edtbridge.edt` → EDT public API (`PredefinedItemUtil`, `IModelObjectFactory`/`MdClassFactory`, BM tasks, `forceExport`). The shared FQN resolver and `MetadataFields` stay untouched. Creation follows EDT's own wizard pattern (factory + `UUID.randomUUID`/`setId` + BM attachment).

**Tech Stack:** Java 17 (OSGi bundle in EDT), EDT 2025.2.5 public bundles, JUnit 5 SDK fixtures, Python wrapper catalog (generated), docs EN/RU.

**Spec:** `design/predefined.md` (approved; includes the reuse audit and verified creation path — read it first).

**Plan location note:** saved under `design/plans/` instead of `docs/superpowers/plans/` because `scripts/check_docs.py` treats every `*.md` under `docs/` as a site page (only `DESIGN.md`/`BACKLOG.md` are exempt) — a plan there would fail the docs gate.

## Global Constraints

- Clean-room: public `org.eclipse.*` / `com._1c.g5.v8.dt.*` API only; no `internal` packages, no decompiled source copied.
- Java 17 bytecode; English code/comments; one tool per class in `...edtbridge.tools`; names `edt_*` snake_case, params camelCase.
- ALL EDT/EMF access inside `...edtbridge.edt` gateways; `...edtbridge.core` stays EDT/Eclipse-free.
- Write tools: `isWrite()=true`, dry-run plan by default, write only on `apply=true` after validation passes; token gate is server-level (`McpServer.writeTokenGate`) — no per-tool token code.
- Do not reinvent: every row of the spec's reuse audit is binding (EDT `PredefinedItemUtil` methods; project `GatewaySupport`, `MetadataObjectTypes`, result/truncation conventions).
- `tool_catalog.json` is generated (`scripts/gen-tool-catalog.py`) — never hand-edited.
- Docs: one table row per tool, RU/EN parity, `python scripts/check_docs.py` must pass. AGENTS.md requires the `tooling-docs-writing` skill for doc edits; it is currently unresolvable in this session — report that, do not claim it was applied.
- Build: `powershell -ExecutionPolicy Bypass -File scripts/build-nomaven.ps1 -Pool "C:/Program Files/1C/1CE/components/1c-edt-2025.2.5+2-x86_64/plugins"`.
- SDK tests: `powershell -ExecutionPolicy Bypass -File scripts/test-sdk.ps1 -Pool "C:/Program Files/1C/1CE/components/1c-edt-2025.2.5+2-x86_64/plugins"` (needs the build first; JUnit jar comes from `scripts/test-java.sh`).
- Core tests: `scripts/test-java.sh`. Wrapper tests: `cd python && python -m pytest -q`.
- Small commits, one thing each, conventional subject (`feat:`, `refactor:`, `docs:`, `test:`).

## Review Focus

1. Same-name items in different folders are legal — path addressing must not report false conflicts (Task 3 test).
2. Number-code owners: a code like `"007"` must go through EDT's `normalizeCode`/`mapStringToValue`, never stored raw (Task 3 test + Task 8 live).
3. Adopted/support-protected objects: modify must refuse fields EDT marks non-editable (`canCodeEdit`/`canDescriptionEdit`/`canTypeDescriptionEdit` false) with a clear message (Task 4 test).
4. Non-hierarchical owners: any `parent`/`itemPath` with folders, and `isFolder=true`, must be rejected where EDT's hierarchy rules forbid them (Task 3 test).
5. Export not accepted after a commit → `applied=true` + explicit WARNING, never a silent success; exception after commit → `ok=false` with cause (Task 8 live check).

---

### Task 1: Extract shared helpers (no behaviour change)

**Files:**
- Create: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/edt/TypeGrammar.java`
- Modify: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/edt/MetadataWriteGateway.java` (move `IDENT` line ~3172, `normalizeOwnerFqn` ~1735, `ParsedType`/`parseType`/`partsOf`/`buildTypeDescription`; keep delegating call sites)
- Modify: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/edt/GatewaySupport.java`

**Interfaces:**
- Produces: `TypeGrammar.parseType(String) → ParsedType`, `TypeGrammar.partsOf(ParsedType)`, `TypeGrammar.buildTypeDescription(IBmTransaction, ParsedType, Version)` (same signatures as today, now package-static in `TypeGrammar`); `GatewaySupport.IDENT` (`Pattern`, exact regex `^[\p{L}_][\p{L}\p{N}_]*$` moved verbatim); `GatewaySupport.normalizeOwnerFqn(String)` (body moved verbatim; uses `core.MetadataObjectTypes.resolve`).
- `MetadataWriteGateway` keeps thin private delegates so its call sites and existing tests are unchanged. `DcsEdit.IDENT` (core, different regex) is NOT touched.

- [ ] **Step 1:** Move the four type-grammar members into `TypeGrammar` and the two helpers into `GatewaySupport`; replace originals with delegates. No logic edits.
- [ ] **Step 2:** Build + run SDK tests → all existing tests PASS (this task's test is the unchanged suite).
- [ ] **Step 3:** Run `scripts/test-java.sh` → core tests PASS.
- [ ] **Step 4:** Commit `refactor: extract type grammar and shared identifier/FQN helpers`.

### Task 2: PredefinedGateway — read path

**Files:**
- Create: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/edt/PredefinedGateway.java`
- Modify: `io.github.keyfire.edtbridge/META-INF/MANIFEST.MF` (add `com._1c.g5.v8.dt.md` to `Require-Bundle`)
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Consumes: `PredefinedItemUtil.getPredefined/getPredefinedChildItems/isPredefinedItemFolder/getPredefinedItemCode`, `GatewaySupport.describeCause`.
- Produces (later tasks rely on these exact names):
  - `public PredefinedResult getPredefined(String projectName, String ownerFqn)`
  - `public static final class ItemNode { public String path, name, id, code, description; public boolean isFolder; public List<ItemNode> children; }`
  - `public static final class PredefinedResult { public boolean ok, truncated; public int total; public String ownerFqn, ownerType, message; public List<ItemNode> items; }`
  - package-static `List<ItemNode> treeOf(Predefined container, int cap)` — node cap **500**, depth-first, `path` = slash-joined names from root; `total` counts all nodes, `truncated` when cap hit (the `RefResult` convention).
  - package-static `String codeOf(PredefinedItem item)` — renders `getPredefinedItemCode` result as String.

- [ ] **Step 1: Failing tests** (fixture style of `MetadataAndFormRegressionTest`: `MdClassFactory.eINSTANCE.createCatalog()`, `createCatalogPredefined()`, `createCatalogPredefinedItem()`; attach via `catalog.setPredefined(...)`, items via `getItems()`/`getContent()`):
  - `treeRendersNestedPathsWithCodeAndFolder`: root folder `Группа` (isFolder=true) containing item `Элемент` (code "001") → `treeOf` yields paths `Группа` and `Группа/Элемент`, `codeOf` = "001", folder flag true only for the folder.
  - `treeCapMarksTruncated`: 501 flat items, cap 500 → 500 nodes, `truncated` semantics (assert via `treeOf` size; result-level flag asserted in the live task).
  - `unsupportedOwnerHasNoPredefined`: `PredefinedItemUtil.isPredefinedSupports(document)` is false (Document fixture).
- [ ] **Step 2:** Build + `test-sdk.ps1` → new tests FAIL (class missing).
- [ ] **Step 3:** Implement `ItemNode`, `PredefinedResult`, `treeOf`, `codeOf`, and `getPredefined` plumbing (project open → `ServiceAccess.get(IBmModelManager)` → model → `executeReadonlyTask` → `tx.getTopObjectByFqn(GatewaySupport.normalizeOwnerFqn(fqn))` → `PredefinedItemUtil.getPredefined`; null container → `ok=true`, empty items).
- [ ] **Step 4:** Build + `test-sdk.ps1` → PASS. Commit `feat: predefined gateway read path`.

### Task 3: Add path

**Files:**
- Modify: `.../edt/PredefinedGateway.java`
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Consumes: Task 1 `TypeGrammar.*`; Task 2 `ItemNode`/`codeOf`; EDT `PredefinedItemUtil.isAddEnabledForSelectedPredefinedItem/mapStringToValue/normalizeCode/generatePredefinedItemUniqueCode/isCheckUnique/getCodeType/getCodeLength/getDescriptionLength/findPredefinedItemByName`, `IModelObjectFactory.create(EClass, IV8Project)` with EMF-factory fallback (the `addMember` pattern), `McoreFactory` only if `mapStringToValue` proves insufficient live.
- Produces:
  - `public AddResult addPredefined(String projectName, String ownerFqn, String name, String parent, String code, String description, Boolean isFolder, String typeSpec, boolean apply)`
  - `public static final class AddResult { public boolean ok, applied; public String ownerFqn, ownerType, name, parent, fqn, plan, message; public Boolean nameAvailable, codeAvailable; public List<String> conflictingPaths; public Map<String,Object> properties; }` (`fqn` reported as `ownerFqn + ".Predefined." + path` — a bridge-side label, NOT a BM FQN)
  - package-static `PredefinedItem resolvePath(EObject owner, String path)` (walks `getPredefinedChildItems`, case-insensitive segments; null when missing/ambiguous-free by construction)
  - package-static `PredefinedItem createAndAttach(EObject owner, PredefinedItem parent, String name, String code, String description, boolean isFolder, TypeDescription type)` — container auto-created via factory + `setPredefined` when null; item via factory; `setId(UUID.randomUUID())`; code via `mapStringToValue` (code null → `generatePredefinedItemUniqueCode`); attach through `PredefinedItemUtil.getItemsFeature`.

- [ ] **Step 1: Failing tests:**
  - `siblingNameConflictOnlyWithinParent` (Review Focus 1): item `Элемент` under folder A; adding `Элемент` under folder B is `nameAvailable=true`; under A → conflict with path `A/Элемент`.
  - `codeConflictIsTreeWide`: code "001" anywhere in the tree → `codeAvailable=false` when `isCheckUnique` true.
  - `numberCodeNormalized` (Review Focus 2): number-code catalog fixture (`setCodeType`/code length per mdclass), code "7" → stored rendered code equals `PredefinedItemUtil.normalizeCode(...)` output, not raw "7".
  - `folderRulesFollowHierarchy` (Review Focus 4): non-hierarchical catalog → `isFolder=true` rejected; parent path on non-hierarchical owner rejected.
  - `containerAutoCreatedWithId`: catalog with null predefined → `createAndAttach` produces container + item with non-null `id`, name/code/description set.
  - `coctTypeParsedAndAttached`: CoCT fixture, `typeSpec="Строка(10)"` → item `getType()` non-null, rendered via `GatewaySupport.renderType` = "Строка(10)"; unparseable type → validation message.
- [ ] **Step 2:** Build + `test-sdk.ps1` → FAIL.
- [ ] **Step 3:** Implement validation (identifier via `GatewaySupport.IDENT`; sibling/code checks; `isAddEnabledForSelectedPredefinedItem` for placement — if live semantics differ, fall back to `isPredefinedItemFolder` + hierarchy checks and record the finding in the design doc) and `createAndAttach`; public `addPredefined` with the house two-stage flow (readonly validate → `ok`/`plan`; apply → `model.execute` re-validate + create + `forceExport(dtProject, ownerFqn)`; messages exactly the house wording: "apply refused (nothing written)", export WARNING).
- [ ] **Step 4:** Build + `test-sdk.ps1` → PASS. Commit `feat: predefined add with plan/apply`.

### Task 4: Modify path

**Files:**
- Modify: `.../edt/PredefinedGateway.java`
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Consumes: Task 3 `resolvePath`, `createAndAttach` helpers; EDT `canCodeEdit/canDescriptionEdit/canTypeDescriptionEdit`.
- Produces: `public ModifyResult modifyPredefined(String projectName, String ownerFqn, String itemPath, String newName, String code, String description, Boolean isFolder, boolean apply)`; `public static final class ModifyResult { public boolean ok, applied; public String ownerFqn, itemPath, plan, message; public Boolean nameAvailable, codeAvailable; public Map<String,Object> properties; }`. Omitted param = keep current value (house modify convention). `id` never changes.

- [ ] **Step 1: Failing tests:**
  - `modifyPreservesId`: set code/description on a fixture item → same `id` before/after.
  - `renameChecksSiblingsOnly`: rename to a name used in another folder → allowed; in own folder → conflict.
  - `nonEditableFieldRefused` (Review Focus 3): item whose `canCodeEdit` is false (fixture per EDT's rule — adopted/extension state; if not constructible offline, assert the gate calls the util via a protected-owner fixture and verify live in Task 8) → code change refused with message naming the field.
  - `codeConflictExcludesSelf`: keeping own code is not a conflict.
- [ ] **Step 2:** Build + `test-sdk.ps1` → FAIL.
- [ ] **Step 3:** Implement (readonly validate → plan; apply → re-resolve by path, re-check, set in place, `forceExport`).
- [ ] **Step 4:** Build + `test-sdk.ps1` → PASS. Commit `feat: predefined modify preserving item id`.

### Task 5: Tools + registration

**Files:**
- Create: `.../tools/PredefinedTool.java`, `.../tools/AddPredefinedTool.java`, `.../tools/ModifyPredefinedTool.java`
- Modify: `.../mcp/McpServer.java` (fields ~342-425, `tools.add(...)` ~897-972, dispatch if-chain ~1205-1269, status-page `WRITE_TOOLS` line ~317), `.../core/ToolSets.java` (`OUTSIDE`, next to `edt_add_attribute`)
- Test: `python/tests/test_predefined_catalog.py`

**Interfaces:**
- Consumes: gateway public methods (Tasks 2-4); `McpServer.textResult/toolError`; descriptor style of `AddAttributeTool` (EN `description` + `descriptionRu`, `inputSchema`, required array).
- Produces: tools `edt_predefined` (read; params `projectName`, `ownerFqn`), `edt_add_predefined` (write; `projectName`, `ownerFqn`, `name` required; `parent`, `code`, `description`, `isFolder`, `type`, `apply` optional), `edt_modify_predefined` (write; `projectName`, `ownerFqn`, `itemPath` required; `newName`, `code`, `description`, `isFolder`, `apply` optional). Write descriptors carry the house token/EDITABLE/dry-run wording.

- [ ] **Step 1: Failing test** — `python/tests/test_predefined_catalog.py` following `test_add_template_catalog.py`: asserts the three names exist in the catalog, write flags/`apply` param present on the two writers, required params exact.
- [ ] **Step 2:** Run `python -m pytest tests/test_predefined_catalog.py -q` → FAIL.
- [ ] **Step 3:** Implement tool classes + registration (incl. `WRITE_TOOLS` JS list and `ToolSets.OUTSIDE`).
- [ ] **Step 4:** Build; `scripts/test-java.sh` → ToolSets placement test PASS; regenerate catalog: `python scripts/gen-tool-catalog.py --pool "C:/Program Files/1C/1CE/components/1c-edt-2025.2.5+2-x86_64/plugins"`; `python -m pytest -q` → PASS.
- [ ] **Step 5:** Commit `feat: register predefined tools (read/add/modify)`.

### Task 6: Bounded summary in metadata details

**Files:**
- Modify: `.../edt/MetadataReadGateway.java` (`MdDetails` + details assembly ~line 151), `.../tools/MetadataDetailsTool.java` (JSON + descriptor text)
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java` (or `MetadataAndFormRegressionTest` if its `specifics()` fixture path fits better)

**Interfaces:**
- Produces: `MdDetails.predefinedSummary` — `null` for owners without predefined; otherwise `{ total: int, topLevel: [names… capped at 20], truncated: boolean }`; computed via `PredefinedItemUtil` (no new tree code). Tool JSON gains `predefinedSummary` and the descriptor mentions `edt_predefined` for the full tree.

- [ ] **Step 1: Failing test:** catalog fixture with 25 root items → summary `total=25`, `topLevel.size()=20`, `truncated=true`; Document fixture → summary null.
- [ ] **Step 2:** Build + `test-sdk.ps1` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Build + `test-sdk.ps1` → PASS. Commit `feat: bounded predefined summary in metadata details`.

### Task 7: Docs, changelog, checks

**Files:**
- Modify: `docs/tools/read-metadata.md` + `docs/ru/tools/read-metadata.md` (one row: `edt_predefined`), `docs/tools/write-objects.md` + `docs/ru/tools/write-objects.md` (one row covering `edt_add_predefined` · `edt_modify_predefined`, house row style), `CHANGELOG.md` + `docs/ru/CHANGELOG.ru.md` (entry per change)
- Generated: mirrored pages via `node scripts/sync-docs.mjs`

**Interfaces:**
- Consumes: final descriptors from Task 5 (docs describe them, not the reverse).

- [ ] **Step 1:** Resolve `tooling-docs-writing` skill (installed skills, then `~/.codex/skills/…`, `~/.agents/skills/…`). If unresolvable/denied: report it missing per AGENTS.md and proceed only with the user's explicit go-ahead.
- [ ] **Step 2:** Write rows + changelog entries EN/RU; run `node scripts/sync-docs.mjs`.
- [ ] **Step 3:** `python scripts/check_docs.py` → PASS; `cd python && python -m pytest -q` → PASS (runs the same check).
- [ ] **Step 4:** Commit `docs: predefined tools catalogue and changelog (EN/RU)`.

### Task 8: Live EDT verification (house rule — gateways are verified live)

**Files:** none created; findings recorded in `design/predefined.md` (and a correction doc if a verified claim proves wrong).

- [ ] **Step 1:** Build → `scripts/run-headless.ps1 -Workspace <ws> -FromBuild` (stops old session, sole jar in `dropins/`, version check exit 3 on mismatch).
- [ ] **Step 2:** On a test project with a Catalog: `edt_predefined` reads existing items; `edt_add_predefined` `apply=false` → plan; `apply=true` → item exists in model AND `Predefined.xml` on disk contains it (Review Focus 5: also confirm the WARNING path wording by reading the result contract).
- [ ] **Step 3:** Repeat add/modify for ChartOfCharacteristicTypes (with `type`), ChartOfAccounts, ChartOfCalculationTypes; confirm `mapStringToValue` return handling and `isAddEnabledForSelectedPredefinedItem` semantics; pin number-code normalization live (Review Focus 2).
- [ ] **Step 4:** `edt_metadata_details` shows the bounded summary; `edt_modify_predefined` preserves `id` live; adopted-object refusal behaves (Review Focus 3).
- [ ] **Step 5:** Record results in the design doc; commit any fixes as their own small commits; update the initiative page if scope changed.