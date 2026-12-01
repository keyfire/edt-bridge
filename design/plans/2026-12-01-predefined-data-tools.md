# Predefined Data Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose EDT predefined items over MCP — get/add/set — via three tools backed by a new `PredefinedGateway`.

**Architecture:** Approach A (approved design, senior-reviewed): thin tool classes → one new gateway in `...edtbridge.edt` → EDT public API (`PredefinedItemUtil`, `IModelObjectFactory`/`MdClassFactory`, BM tasks, `forceExport`). The shared FQN resolver, `MetadataFields`, `MetadataReadGateway` and the type grammar stay untouched; CoCT types consume the EXISTING shared entry point `MetadataWriteGateway.typeDescriptionFor`. Creation follows EDT's own wizard pattern (factory + `UUID.randomUUID`/`setId` + BM attachment).

**Tech Stack:** Java 17 (OSGi bundle in EDT), EDT 2025.2.5 public bundles, JUnit 5 SDK fixtures, Python wrapper catalog (generated), docs EN/RU.

**Spec:** `design/predefined.md` (approved + review outcome recorded — read it first, especially the reuse audit).

**Review history:** v1 of this plan had 8 tasks; a senior-reviewer pass (commit fb943e0) cut the `TypeGrammar` extraction (reinvented the existing `typeDescriptionFor` sharing mechanism), deferred the `edt_metadata_details` summary to v2, merged the helper micro-move into Task 1, and replaced an invented 500-node cap with the house caller-`limit` convention. All minor findings are folded into the tasks below.

**Plan location note:** under `design/plans/` because `scripts/check_docs.py` treats every `*.md` under `docs/` as a site page (only `DESIGN.md`/`BACKLOG.md` exempt).

## Global Constraints

- Clean-room: public `org.eclipse.*` / `com._1c.g5.v8.dt.*` API only; no `internal` packages, no decompiled source copied.
- Java 17 bytecode; English code/comments; one tool per class in `...edtbridge.tools`; names `edt_*` snake_case, params camelCase.
- ALL EDT/EMF access inside `...edtbridge.edt` gateways; `...edtbridge.core` stays EDT/Eclipse-free.
- Write tools: `isWrite()=true`, dry-run plan by default, write only on `apply=true` after validation passes; token gate is server-level (`McpServer.writeTokenGate`) — no per-tool token code.
- Do not reinvent: every row of the spec's reuse audit is binding. Type specs go through `new MetadataWriteGateway().typeDescriptionFor(tx, spec, version, false)` (the `MetadataSettingsGateway:168` pattern) — null = unparseable, readable throw = unresolvable.
- `tool_catalog.json` is generated (`scripts/gen-tool-catalog.py`) — never hand-edited.
- Docs: one table row per tool, RU/EN parity, `python scripts/check_docs.py` must pass. AGENTS.md requires the `tooling-docs-writing` skill for doc edits; currently unresolvable in this session — report that, do not claim it was applied.
- Build: `powershell -ExecutionPolicy Bypass -File scripts/build-nomaven.ps1 -Pool "C:/Program Files/1C/1CE/components/1c-edt-2025.2.5+2-x86_64/plugins"`.
- SDK tests: `powershell -ExecutionPolicy Bypass -File scripts/test-sdk.ps1 -Pool "C:/Program Files/1C/1CE/components/1c-edt-2025.2.5+2-x86_64/plugins"` (build first; JUnit jar comes from `scripts/test-java.sh`).
- Core tests: `scripts/test-java.sh`. Wrapper tests: `cd python && python -m pytest -q`.
- Small commits, one thing each, conventional subject (`feat:`, `refactor:`, `docs:`, `test:`).

## Review Focus

1. Same-name items in different folders are legal — path addressing must not report false conflicts (Task 2 test).
2. Number-code owners: codes go through EDT's `mapStringToValue`/`normalizeCode`, never stored raw — INCLUDING the auto-generated code path (Task 2 test + Task 6 live).
3. Adopted/support-protected objects: modify refuses fields EDT marks non-editable (`canCodeEdit`/`canDescriptionEdit`/`canTypeDescriptionEdit` false) with a clear message (Task 3 test).
4. Non-hierarchical owners: `parent` paths with folders and `isFolder=true` rejected where hierarchy rules forbid them — deterministic checks, offline-testable (Task 2 test).
5. Export not accepted after commit → `applied=true` + explicit WARNING, never silent success; exception after commit → `ok=false` with cause (Task 6 live check).

---

### Task 1: Helper micro-move + PredefinedGateway read path

**Files:**
- Modify: `.../edt/GatewaySupport.java` (receive `IDENT` + `normalizeOwnerFqn`, bodies verbatim), `.../edt/MetadataWriteGateway.java` (delegate, ~3172/~1735), `.../edt/TemplateWriteGateway.java` (identical IDENT at :74 delegates; other variants untouched)
- Create: `.../edt/PredefinedGateway.java`
- Modify: `io.github.keyfire.edtbridge/META-INF/MANIFEST.MF` (add `com._1c.g5.v8.dt.md` to `Require-Bundle`)
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Consumes: `PredefinedItemUtil.getPredefined/getPredefinedChildItems/isPredefinedItemFolder/getPredefinedItemCode/isPredefinedSupports`, `GatewaySupport.describeCause`, `core.MetadataObjectTypes.resolve`.
- Produces (later tasks rely on these exact names):
  - `GatewaySupport.IDENT` (`Pattern`, regex `^[\p{L}_][\p{L}\p{N}_]*$` verbatim), `GatewaySupport.normalizeOwnerFqn(String)`.
  - `public PredefinedResult getPredefined(String projectName, String ownerFqn, int limit)` — `limit` default 200 at the tool layer, `<=0` = no cap (house `getReferences` convention).
  - `public static final class ItemNode { public String path, name, id, code, description; public boolean isFolder; public List<ItemNode> children; }`
  - `public static final class PredefinedResult { public boolean ok, truncated; public int total; public String ownerFqn, ownerType, message; public List<ItemNode> items; }`
  - package-static `List<ItemNode> treeOf(Predefined container, int cap)` — depth-first, `path` = slash-joined names from root; `total` counts ALL nodes; result-level `truncated` set when cap hit.
  - package-static `String codeOf(PredefinedItem item)` — renders `getPredefinedItemCode` as String.

- [ ] **Step 1:** Move IDENT + normalizeOwnerFqn to GatewaySupport; delegates in both gateways. Build + `test-sdk.ps1` + `test-java.sh` → existing suites PASS. Commit `refactor: share identifier pattern and owner FQN normalization`.
- [ ] **Step 2: Failing tests** (fixture style of `MetadataAndFormRegressionTest`: real `MdClassFactory` EMF objects; boundary mocked with `java.lang.reflect.Proxy` where needed):
  - `treeRendersNestedPathsWithCodeAndFolder`: folder `Группа` containing item `Элемент` (code "001") → paths `Группа`, `Группа/Элемент`; `codeOf`="001"; folder flag only on the folder.
  - `treeLimitMarksTruncatedOffline`: 201 flat items, cap 200 → 200 nodes returned AND result-level `truncated=true`, `total=201` (assert offline via the Proxy boundary fixture — not deferred to live).
  - `unsupportedOwnerHasNoPredefined`: `isPredefinedSupports(document)` false.
- [ ] **Step 3:** Build + `test-sdk.ps1` → new tests FAIL (class missing).
- [ ] **Step 4:** Implement `ItemNode`, `PredefinedResult`, `treeOf`, `codeOf`, `getPredefined` plumbing (project open → `ServiceAccess.get(IBmModelManager)` → model → `executeReadonlyTask` → `tx.getTopObjectByFqn(GatewaySupport.normalizeOwnerFqn(fqn))` → `PredefinedItemUtil.getPredefined`; null container → `ok=true`, empty items).
- [ ] **Step 5:** Build + `test-sdk.ps1` → PASS. Commit `feat: predefined gateway read path`.

### Task 2: Add path

**Files:**
- Modify: `.../edt/PredefinedGateway.java`
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Consumes: Task 1 helpers; `new MetadataWriteGateway().typeDescriptionFor(tx, spec, version, false)` for CoCT; EDT `PredefinedItemUtil.mapStringToValue/normalizeCode/generatePredefinedItemUniqueCode/isCheckUnique/getCodeType/getCodeLength/getDescriptionLength/findPredefinedItemByName/getItemsFeature`, `IModelObjectFactory.create(EClass, IV8Project)` with EMF-factory fallback (the `addMember` pattern).
- Produces:
  - `public AddResult addPredefined(String projectName, String ownerFqn, String name, String parent, String code, String description, Boolean isFolder, String typeSpec, boolean apply)`
  - `public static final class AddResult { public boolean ok, applied; public String ownerFqn, ownerType, name, parent, itemPath, plan, message; public Boolean nameAvailable, codeAvailable; public List<String> conflictingPaths; public Map<String,Object> properties; }` — `itemPath` = slash path incl. the new item, round-trips into `edt_modify_predefined` (NO pseudo-FQN label).
  - package-static `PredefinedItem resolvePath(EObject owner, String path)` (walks `getPredefinedChildItems`, case-insensitive segments).
  - package-static `PredefinedItem createAndAttach(EObject owner, PredefinedItem parent, String name, String code, String description, boolean isFolder, TypeDescription type)` — container auto-created via factory + `setPredefined` when null; item via factory; `setId(UUID.randomUUID())`; **code path: `code==null → generatePredefinedItemUniqueCode(owner)` (returns String) THEN ALWAYS `mapStringToValue(codeString, owner)`** — never store a raw String into a Value feature; attach through `getItemsFeature`.
  - Placement validation: deterministic checks PRIMARY (parent exists, `isPredefinedItemFolder`, owner hierarchy via `isHierarchical`/`isHierarchyFoldersAndItems`); `isAddEnabledForSelectedPredefinedItem` is a UI-selection helper — live cross-check only in Task 6, not the offline contract.

- [ ] **Step 1: Failing tests:**
  - `siblingNameConflictOnlyWithinParent` (RF1): `Элемент` under folder A; adding under B → `nameAvailable=true`; under A → conflict path `A/Элемент`.
  - `codeConflictIsTreeWide`: code "001" anywhere → `codeAvailable=false` when `isCheckUnique` true.
  - `numberCodeNormalized` (RF2): number-code catalog fixture → stored rendered code equals EDT `normalizeCode(...)` output, not raw input; ALSO auto-code path: null code on number-code owner → generated code passes through `mapStringToValue` (assert stored object type is the Value kind, not String).
  - `folderRulesFollowHierarchy` (RF4): non-hierarchical catalog → `isFolder=true` rejected; parent path rejected.
  - `containerAutoCreatedWithId`: null predefined → container + item created, non-null `id`, fields set.
  - `coctTypeViaSharedEntryPoint`: CoCT fixture, `typeSpec="Строка(10)"` → `getType()` renders "Строка(10)" via `GatewaySupport.renderType`; unparseable → validation message (typeDescriptionFor null path).
- [ ] **Step 2:** Build + `test-sdk.ps1` → FAIL.
- [ ] **Step 3:** Implement validation (identifier via `GatewaySupport.IDENT`; sibling/code checks; placement rules above) + `createAndAttach` + public `addPredefined` with the house two-stage flow (readonly validate → `ok`/`plan`; apply → `model.execute` re-validate + create + `forceExport(dtProject, ownerFqn)`; house wording: "apply refused (nothing written)", export WARNING).
- [ ] **Step 4:** Build + `test-sdk.ps1` → PASS. Commit `feat: predefined add with plan/apply`.

### Task 3: Modify path

**Files:**
- Modify: `.../edt/PredefinedGateway.java`
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Consumes: Task 2 `resolvePath`; EDT `canCodeEdit/canDescriptionEdit/canTypeDescriptionEdit`.
- Produces: `public ModifyResult modifyPredefined(String projectName, String ownerFqn, String itemPath, String newName, String code, String description, Boolean isFolder, boolean apply)`; `public static final class ModifyResult { public boolean ok, applied; public String ownerFqn, ownerType, itemPath, plan, message; public Boolean nameAvailable, codeAvailable; public Map<String,Object> properties; }`. Omitted param = keep current value. `id` never changes.

- [ ] **Step 1: Failing tests:**
  - `modifyPreservesId`: code/description change → same `id`.
  - `renameChecksSiblingsOnly`: name used in another folder → allowed; own folder → conflict.
  - `nonEditableFieldRefused` (RF3): item with `canCodeEdit` false → code change refused, message names the field (if the protected state is not constructible offline, pin the gate via fixture + verify live in Task 6).
  - `codeConflictExcludesSelf`: keeping own code is not a conflict.
- [ ] **Step 2:** Build + `test-sdk.ps1` → FAIL.
- [ ] **Step 3:** Implement (readonly validate → plan; apply → re-resolve by path, re-check, set in place, `forceExport`).
- [ ] **Step 4:** Build + `test-sdk.ps1` → PASS. Commit `feat: predefined modify preserving item id`.

### Task 4: Tools + registration

**Files:**
- Create: `.../tools/PredefinedTool.java`, `.../tools/AddPredefinedTool.java`, `.../tools/ModifyPredefinedTool.java`
- Modify: `.../mcp/McpServer.java` (fields ~342-425, `tools.add(...)` ~897-972, dispatch ~1205-1269, `WRITE_TOOLS` ~317), `.../core/ToolSets.java` (`OUTSIDE`, next to `edt_add_attribute`)
- Test: `python/tests/test_predefined_catalog.py`

**Interfaces:**
- Consumes: gateway public methods (Tasks 1-3); `McpServer.textResult/toolError`; descriptor style of `AddAttributeTool` (EN + `descriptionRu`, `inputSchema`, required array); `FindReferencesTool` `limit` param style (integer, default 200).
- Produces: `edt_predefined` (read; `projectName`, `ownerFqn` required; `limit` optional integer default 200), `edt_add_predefined` (write; `projectName`, `ownerFqn`, `name` required; `parent`, `code`, `description`, `isFolder`, `type`, `apply` optional), `edt_modify_predefined` (write; `projectName`, `ownerFqn`, `itemPath` required; `newName`, `code`, `description`, `isFolder`, `apply` optional). Write descriptors carry house token/EDITABLE/dry-run wording; ALL three descriptors cross-reference each other (discoverability mitigation for the deferred details summary).

- [ ] **Step 1: Failing test** — `python/tests/test_predefined_catalog.py` per `test_add_template_catalog.py`: three names present, `apply` on the two writers, required params exact, `limit` on the reader.
- [ ] **Step 2:** `python -m pytest tests/test_predefined_catalog.py -q` → FAIL.
- [ ] **Step 3:** Implement tool classes + registration (incl. `WRITE_TOOLS` JS list, `ToolSets.OUTSIDE`).
- [ ] **Step 4:** Build; `scripts/test-java.sh` → ToolSets placement test PASS; `python scripts/gen-tool-catalog.py --pool "C:/Program Files/1C/1CE/components/1c-edt-2025.2.5+2-x86_64/plugins"`; `python -m pytest -q` → PASS.
- [ ] **Step 5:** Commit `feat: register predefined tools (read/add/modify)`.

### Task 5: Docs, changelog, checks

**Files:**
- Modify: `docs/tools/read-metadata.md` + `docs/ru/tools/read-metadata.md` (row: `edt_predefined`), `docs/tools/write-objects.md` + `docs/ru/tools/write-objects.md` (row: `edt_add_predefined` · `edt_modify_predefined`, house row style), `CHANGELOG.md` + `docs/ru/CHANGELOG.ru.md`
- Generated: mirrors via `node scripts/sync-docs.mjs`

- [ ] **Step 1:** Resolve `tooling-docs-writing` skill (installed skills, then `~/.codex/skills/…`, `~/.agents/skills/…`). If unresolvable/denied: report missing per AGENTS.md; proceed only with the user's explicit go-ahead.
- [ ] **Step 2:** Write rows + changelog entries EN/RU (rows cross-reference the tools; mention `Predefined.xml` serialization and the plan/apply contract); `node scripts/sync-docs.mjs`.
- [ ] **Step 3:** `python scripts/check_docs.py` → PASS; `cd python && python -m pytest -q` → PASS.
- [ ] **Step 4:** Commit `docs: predefined tools catalogue and changelog (EN/RU)`.
- [ ] **Step 5:** After the PR opens: `python scripts/changelog-link.py <pr-number>` (CONTRIBUTING rule — link arrives in its own commit).

### Task 6: Live EDT verification (house rule — gateways are verified live)

**Files:** none created; findings recorded in `design/predefined.md`.

- [ ] **Step 1:** Build → `scripts/run-headless.ps1 -Workspace <ws> -FromBuild` (sole jar in `dropins/`, version check exit 3 on mismatch).
- [ ] **Step 2:** Catalog: `edt_predefined` reads existing items (exercise `limit`/`truncated`); `edt_add_predefined` `apply=false` → plan; `apply=true` → item in model AND in `Predefined.xml` on disk (RF5: confirm WARNING wording path).
- [ ] **Step 3:** Add/modify for ChartOfCharacteristicTypes (with `type`), ChartOfAccounts, ChartOfCalculationTypes; pin `mapStringToValue` return handling and number-code normalization live (RF2); cross-check `isAddEnabledForSelectedPredefinedItem` against the deterministic rules — record any divergence in the design doc.
- [ ] **Step 4:** `edt_modify_predefined` preserves `id` live; adopted-object refusal behaves (RF3).
- [ ] **Step 5:** Record results in the design doc; fixes as own small commits; update the initiative page if scope changed.