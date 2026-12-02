# Predefined Type Safety Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the CoCT predefined value type visible (`edt_predefined`), editable (`edt_modify_predefined`), and safe (add/modify hard-reject an empty item type or one not contained in the owner's characteristic type before any write).

**Architecture:** Approach A — extend `PredefinedGateway` in place: a package-static containment seam (`typeContainmentError`) driven by offline EMF fixtures, wired into `planAdd`/`planModify`; read path renders types through the existing `GatewaySupport.renderType`. Parsing stays on the shared `MetadataWriteGateway.typeDescriptionFor` entry point; apply stages re-run plan, so checks cover writes.

**Tech Stack:** Java 17 (OSGi bundle), EDT SDK EMF model (`MdClassFactory`, `McoreFactory`, `McoreUtil`, `PredefinedItemUtil`), JUnit 5 offline Proxy-transaction fixtures, Gson tool layer.

**Spec:** `docs/superpowers/specs/2026-12-02-predefined-type-safety-design.md`

## Global Constraints

- Hard reject = `ok=false`, nothing written; no override flag. Empty owner type = "any" → containment check skipped.
- No type grammar of our own: only `new MetadataWriteGateway().typeDescriptionFor(tx, spec, version, false)`.
- EDT/EMF types stay inside the `edt` gateway package; tools only pass strings/booleans.
- Dry-run by default (`apply=false`); token gate unchanged; `forceExport` serializes `Predefined.xml`; item `id` UUID never changes.
- RU/EN parity: every descriptor `description`/`descriptionRu`, every `docs/tools/` row (EN + `docs/ru/tools/`), both changelogs; `python scripts/check_docs.py` must pass.
- TDD per task: failing test first, watch it fail, minimal pass, full suite green.
- Test JVM: plain HotSpot (zulu), never GraalVM (JVMCI ServiceLoader deadlock, pinned 2026-12-01).
- Offline reality (probed 2026-12-01, ledger `.superpowers/sdd/2026-12-01-predefined-data-tools/progress.md`): `canTypeDescriptionEdit` is false on detached EMF items; `typeDescriptionFor` parses reference specs (`СправочникСсылка.X`) offline but NOT platform types (`Строка(N)`) — platform parsing and editable acceptance are live-task pins. Hand-build `TypeDescription` fixtures for seam tests.

## Environment (verified on this machine 2026-12-02)

- EDT 2026.2 pool: `C:/Program Files/1C/1CE/components/1c-edt-2026.2.2+21-x86_64/plugins` (call it `POOL`).
- JDK: `C:\Java\zulu-25` (javac must read Java-25 SDK class files; bytecode stays 17). zulu-17/21/25 all at `C:\Java`.
- Build: `powershell -ExecutionPolicy Bypass -File scripts/build-nomaven.ps1 -Pool POOL -JdkHome C:\Java\zulu-25` (fixed for 2026.2 in commit `fa54d7e`).
- SDK suite: `powershell -ExecutionPolicy Bypass -File scripts/test-sdk.ps1 -Pool POOL -JdkHome C:\Java\zulu-25` (needs `build/bin` + `build/tools/junit-platform-console-standalone-1.11.4.jar` from `scripts/test-java.sh`).
- Core suite: `bash scripts/test-java.sh`. Wrapper suite: `cd python && python -m pytest -q`.
- Catalog: `python scripts/gen-tool-catalog.py --pool POOL --jdk-home C:/Java/zulu-25` (after build); `--check` is the CI parity gate.
- Fallback ONLY if the full build/SDK gate fails for pre-existing reasons: copy `sdk-subset.ps1` + `regen-catalog.ps1` from `.superpowers/sdd/2026-12-01-predefined-data-tools/` into this plan's workspace, pass `-Pool POOL`; record a ledger Ruling (precedent: user-approved option 3, 2026-12-01). Do not silently downgrade.

## Review Focus

1. Composite owner/item types: a composite item type whose every member is in the owner set must pass; one foreign member must fail. → Task 2 seam test.
2. A spec that parses to a non-null but EMPTY `TypeDescription` must be rejected, not written. → Task 2 seam test (empty item type).
3. Rename + type change in one modify call: checks compose, name conflict still reported first. → Task 3 test.
4. CoCT owner with NO predefined container: add with a type still auto-creates the container and sets the type. → Task 2 test.
5. Non-CoCT owners unaffected: Catalog read has no `characteristicType`/node `type`; add/modify with `type` on a Catalog is refused. → Tasks 1–3 tests.

---

### Task 1: Read path — item type + owner characteristic type

**Files:**
- Modify: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/edt/PredefinedGateway.java` (`ItemNode`, `PredefinedResult`, `appendNode`, `readTree`)
- Modify: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/tools/PredefinedTool.java` (`node()`, `call()`, descriptor EN/RU)
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Produces: `ItemNode.type` (`String`, null when unset/not applicable); `PredefinedResult.characteristicType` (`String`, null for non-CoCT owners). Task 4 docs describe these exact JSON keys: node `type`, result `characteristicType`.

- [ ] **Step 0: Branch, workspace, baseline gate**

```bash
git checkout -b feat/predefined-type-safety   # from main HEAD 1fb5e2c
mkdir -p .superpowers/sdd/2026-12-02-predefined-type-safety   # git-ignored; progress.md ledger
```
Run build + all four gates (Environment section) BEFORE any change; record results in `progress.md`. If the full build/SDK gate fails for pre-existing reasons, STOP and ask the user (fallback seam needs a Ruling).

- [ ] **Step 1: Write the failing tests**

Add to `PredefinedGatewayTest` (house fixture style; new helpers `coct(String name)` → `MdClassFactory.eINSTANCE.createChartOfCharacteristicTypes()` with name, `coctItem(String name, boolean folder)` → `ChartOfCharacteristicTypesPredefinedItem`, container `createChartOfCharacteristicTypesPredefined()`; hand-built `Строка(10)` `TypeDescription` exactly as in `coctTypeViaSharedEntryPoint`):

```java
@Test void treeRendersCoctItemType()
// CoCT container: item "Цвет" with hand-built Строка(10) type, folder "Группа" without type.
// treeOf(container, 0): assertEquals("Строка(10)", itemNode.type); assertNull(folderNode.type);
// Catalog tree (existing fixture): assertNull(node.type).

@Test void readTreeExposesOwnerCharacteristicType()
// coct.setType(hand-built Строка(10)); readTree(transaction(Map.of(fqn, coct)), fqn, 200):
// assertEquals("Строка(10)", result.characteristicType);
// Catalog owner: assertNull(result.characteristicType).
```

- [ ] **Step 2: Run to verify RED** — SDK suite command; expected: compile error `cannot find symbol: variable type / characteristicType`.

- [ ] **Step 3: Implement**

`ItemNode`: add `public String type;`. `PredefinedResult`: add `public String characteristicType;`.
`appendNode`: `n.type = item instanceof ChartOfCharacteristicTypesPredefinedItem c ? GatewaySupport.renderType(c.getType()) : null;` (add the import).
`readTree`: after the supports-check, `if (owner instanceof ChartOfCharacteristicTypes c) r.characteristicType = GatewaySupport.renderType(c.getType());`.
`PredefinedTool.node()`: `if (n.type != null) o.addProperty("type", n.type);`. `call()`: same guard for `characteristicType`.
Descriptor EN/RU: name the new `type` per node and `characteristicType` for CoCT owners (apply humanizer; `tooling-docs-writing` is missing — reported per AGENTS.md, precedent ruling 2026-12-01).

- [ ] **Step 4: Run to verify GREEN** — SDK suite: 0 failed; core suite unchanged.
- [ ] **Step 5: Commit** — `feat: expose predefined item type and owner characteristic type in edt_predefined`

---

### Task 2: Containment seam + add enforcement

**Files:**
- Modify: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/edt/PredefinedGateway.java` (`planAdd`, new seam)
- Modify: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/tools/AddPredefinedTool.java` (descriptor wording only)
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Consumes: `GatewaySupport.renderType`, `McoreUtil.getTypeName/flatTypes`, `typeDescriptionFor` (existing).
- Produces: `static String PredefinedGateway.typeContainmentError(TypeDescription itemType, TypeDescription ownerType)` — returns `null` when valid, else the refusal message. Task 3 calls it verbatim.

**Seam rules (pinned):**
- `ownerType` null or `flatTypes` empty → `null` (any type).
- `itemType` null or `flatTypes` empty → message containing `item type is empty`.
- Membership: every `TypeItem` of `flatTypes(itemType)` must have a `McoreUtil.getTypeName` equal to some `getTypeName` in `flatTypes(ownerType)`; else message containing `not contained`.
- Qualifiers only when BOTH flattened lists have size 1: string (name `String`/`Строка`): owner `StringQualifiers.length > 0` and (item length 0 = unlimited, or item length > owner length) → refusal. Number (`Number`/`Число`): owner `NumberQualifiers.precision > 0` and (item precision 0 or > owner) → refusal; item scale > owner scale → refusal. Owner without qualifiers → no constraint. Other categories: membership only.
- Message shape: `type "<renderType(item)>" is not contained in the owner type "<renderType(owner)>"` (+ reason suffix allowed).

**planAdd type block (replaces the existing CoCT block, same location):**
1. `typeSpec` non-blank && folder → `type is not applicable to folders`.
2. `typeSpec` non-blank && owner not CoCT → existing `type is only supported for ChartOfCharacteristicTypes items`.
3. owner CoCT && !folder && `typeSpec` null/blank → `type is required for ChartOfCharacteristicTypes items`.
4. Parse via shared entry point (existing try/catch wording).
5. `typeContainmentError(type, ((ChartOfCharacteristicTypes) owner).getType())` non-null → refuse with it.

- [ ] **Step 1: Write the failing tests**

```java
@Test void containmentSeamRules()
// Direct seam calls, hand-built types: empty owner → null; Строка(20) vs owner Строка(10) → "not contained";
// Строка(0=unlimited) vs owner Строка(10) → refusal; Число(15,2) vs owner Число(10,2) → refusal;
// Число(10,3) vs owner Число(10,2) → refusal (scale); contained single → null;
// composite item {String, Number} ⊆ owner {String, Number, Boolean} → null; one foreign member → refusal;
// null/empty itemType → "item type is empty".

@Test void coctItemRequiresTypeOnAdd()
// planAdd(tx, coctFqn, "Цвет", null, null, null, false, null, LATEST): assertFalse(ok); message contains "type is required".

@Test void folderRejectsTypeOnAdd()
// Hierarchical CoCT (setHierarchical(true), HIERARCHY_FOLDERS_AND_ITEMS): isFolder=true + typeSpec → !ok, "folders".

@Test void addEnforcesContainment()
// Owner type hand-built Строка(10); spec "СправочникСсылка.Товары" (resolves offline against refCatalog("Товары")
// in the transaction map) → !ok, "not contained".
// Owner type built from refCatalog.getProducedTypes().getRefType().getType() (same TypeItem the parser resolves)
// → ok=true.

@Test void addTypeOnCatalogRejected()   // RF5: Catalog + typeSpec → !ok (existing message).

@Test void containerAutoCreatedWithCoctType()   // RF4: CoCT without container, createAndAttach with hand-built td
// → container created, item id non-null, getType() renders "Строка(10)".
```

- [ ] **Step 2: Run to verify RED** — compile error `cannot find symbol: method typeContainmentError` (and assertion failures for the required-type rule).
- [ ] **Step 3: Implement the seam + planAdd block** per the pinned rules above.
- [ ] **Step 4: Run to verify GREEN** — SDK suite 0 failed (existing `coctTypeViaSharedEntryPoint` must stay green: its CoCT owner has NO type → any → ok).
- [ ] **Step 5: Update `AddPredefinedTool` descriptor** — `type` prop: required for CoCT items, must be contained in the owner type, refused on folders; EN/RU tool descriptions match. Humanizer applied.
- [ ] **Step 6: Commit** — `feat: require and containment-check the CoCT predefined value type on add`

---

### Task 3: Modify — type parameter end to end

**Files:**
- Modify: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/edt/PredefinedGateway.java` (`modifyPredefined`, `planModify`, `modifyInPlace`)
- Modify: `io.github.keyfire.edtbridge/src/io/github/keyfire/edtbridge/tools/ModifyPredefinedTool.java` (schema + pass-through + EN/RU)
- Test: `tests/sdk/io/github/keyfire/edtbridge/edt/PredefinedGatewayTest.java`

**Interfaces:**
- Consumes: Task 2 `typeContainmentError(TypeDescription, TypeDescription)`.
- Produces (exact signatures; update ALL call sites):
  - `public ModifyResult modifyPredefined(String projectName, String ownerFqn, String itemPath, String newName, String code, String description, Boolean isFolder, String typeSpec, boolean apply)`
  - `static ModifyResult planModify(IBmTransaction tx, String ownerFqn, String itemPath, String newName, String code, String description, Boolean isFolder, String typeSpec, Version version)`
  - `static void modifyInPlace(EObject owner, PredefinedItem item, String newName, String code, String description, Boolean isFolder, TypeDescription type)`
  - JSON tool param: `type` (string, optional). `ModifyResult.properties` gains `currentType` and `type` (rendered strings).

**planModify type block (after the description-length check, before `r.ok=true`), order pinned:**
1. `typeSpec != null` && blank → `type cannot be cleared` refusal.
2. `typeSpec != null` && owner not CoCT → `type is only supported for ChartOfCharacteristicTypes items`.
3. `typeSpec != null` && item is a folder && `!Boolean.FALSE.equals(isFolder)` → `type is not applicable to folders`.
4. Parse via shared entry point (add `final Version version = GatewaySupport.projectVersion(project);` in `modifyPredefined`, pass to both plan calls).
5. `typeContainmentError(parsed, coct.getType())` → refuse (BEFORE the editability gate, house availability-first pattern).
6. `!PredefinedItemUtil.canTypeDescriptionEdit(item)` → `type is not editable on this item (adopted or support-protected)`.
7. Folder→item conversion (`Boolean.FALSE.equals(isFolder)` && item currently folder && owner CoCT): final type = parsed, else existing item type; empty → `converting a folder to an item requires a non-empty type`.
Plan changes list: `type -> <renderType(parsed)>`. `modifyInPlace`: set `type` via `eClass().getEStructuralFeature("type")` when non-null (createAndAttach pattern); apply stage parses `typeSpec` exactly like add.

- [ ] **Step 1: Write the failing tests**

```java
@Test void modifyBlankTypeRejected()        // typeSpec "" → !ok, "type cannot be cleared".
@Test void modifyTypeOnCatalogRejected()    // RF5: Catalog + typeSpec → !ok.
@Test void modifyTypeContainmentRefused()   // owner hand-built Строка(10), spec СправочникСсылка.Товары → !ok "not contained" (before gate).
@Test void modifyTypeRefusedWhenNonEditable() // contained reference spec (owner type from refCatalog ref TypeItem)
// → !ok, message contains "type is not editable" (offline gate is false on detached items — pinned reality).
@Test void folderToItemRequiresType()       // CoCT folder without type, isFolder=false, typeSpec null → !ok.
@Test void renameAndTypeCompose()           // RF3: rename conflict + typeSpec → name conflict reported first (nameAvailable=false).
@Test void modifyInPlaceSetsTypeKeepingId() // drive setter with hand-built Строка(10): getType renders, id unchanged, name/code untouched.
```
Also: append `null, Version.LATEST` to EVERY existing `planModify` call site (7→9 args) and `null` to `modifyInPlace` call sites (6→7 args).

- [ ] **Step 2: Run to verify RED** — compile errors on the new signatures.
- [ ] **Step 3: Implement** gateway changes + `ModifyPredefinedTool` (`type` strProp, pass `getStr(args, "type")`, EN/RU descriptions: type editable, containment-checked, refused when non-editable).
- [ ] **Step 4: Run to verify GREEN** — SDK suite 0 failed; core + wrapper suites unchanged.
- [ ] **Step 5: Commit** — `feat: edit the CoCT predefined value type via edt_modify_predefined with containment and editability gates`

---

### Task 4: Docs, catalog, changelog

**Files:**
- Modify: `docs/tools/write-objects.md:20` + `docs/ru/tools/write-objects.md:20` (add/modify row)
- Modify: `docs/tools/read-metadata.md:16` + `docs/ru/tools/read-metadata.md:16` (read row)
- Modify: `CHANGELOG.md` (Unreleased) + `docs/ru/CHANGELOG.ru.md`
- Regenerate: packaged tool catalog via `scripts/gen-tool-catalog.py` (edit Java descriptors — done in Tasks 1–3 — never the generated JSON)

**Interfaces:**
- Consumes: JSON keys `type` (node), `characteristicType` (result), tool param `type` on modify; refusal wording from Tasks 2–3.

- [ ] **Step 1: Update the four doc rows** — read row: node `type`, result `characteristicType`; write row: `type` required for CoCT items on add, editable on modify, containment-checked against the owner type, empty owner type = any, refused on folders/non-editable items. RU/EN consistent; humanizer applied.
- [ ] **Step 2: Changelog** — extend the Unreleased predefined bullets (EN + RU) with type visibility/editing/containment; PR link stays pending per house workflow (`changelog-link.py` after the PR opens).
- [ ] **Step 3: Rebuild + regenerate catalog** — build command, then `python scripts/gen-tool-catalog.py --pool POOL --jdk-home C:/Java/zulu-25`.
- [ ] **Step 4: Verify** — `python scripts/check_docs.py` passes; `cd python && python -m pytest -q` passes (catalog parity); full SDK + core suites green.
- [ ] **Step 5: Commit** — `docs: predefined value type visibility, editing and containment rules (RU/EN + catalog)`

---

### Task 5: Live verification (needs user consent; deferrable by explicit Ruling)

**Files:**
- Modify: `.superpowers/sdd/2026-12-02-predefined-type-safety/progress.md` (checklist results)

**Interfaces:**
- Consumes: built jar (`build/`), running EDT with the bridge, a live CoCT with a non-empty characteristic type and a test project.

- [ ] **Step 1: Ask the user** to copy the built jar into EDT `dropins/` and restart EDT (or confirm the wrapper delivers it). Never restart EDT without consent.
- [ ] **Step 2: Run the live checklist over MCP** — record each result in the ledger:
  1. `edt_predefined` on the live CoCT → nodes carry `type`, result carries `characteristicType`.
  2. `edt_add_predefined` CoCT item without `type` → `ok=false`, nothing written.
  3. Add with a type outside the owner type (e.g. `Строка(999)` vs owner `Строка(10)`) → `ok=false`.
  4. Add with a contained type, `apply=true` → created; `Predefined.xml` contains the type; platform-type parsing (`Строка(N)`) works live.
  5. `edt_modify_predefined` `type` change, `apply=true` → type changed in `.mdo`/`Predefined.xml`, id unchanged.
  6. Adopted/support-protected item → type refused naming the field.
- [ ] **Step 3: Commit ledger results** (workspace is git-ignored; record the checklist outcome in the final summary and PR description instead).

---

## Self-review notes

- Spec coverage: goals 1–3 → Tasks 1/3/2+3; non-goals respected (no grammar, no other owners, no repair tool); hard-reject decision → Global Constraints + seam; empty-owner-any → seam rule 1; folder rules → Tasks 2–3; id immutable → Task 3 setter test.
- Type consistency: `typeContainmentError(TypeDescription, TypeDescription)` identical in Tasks 2/3; `planModify` 9-arg and `modifyInPlace` 7-arg signatures match every call-site instruction.
- Known offline limits are pins, not gaps: editable acceptance + platform parsing live in Task 5 (precedent: 2026-12-01 option-3 deferral).
