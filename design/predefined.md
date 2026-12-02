# Predefined data tools — design (approved approach A)

Initiative page: `kp-a4daa13d66a54058ad1d0f6eaa731986`.
Status: design approved; creation path verified against EDT 2025.2.5 public API (see below).

## Goal

Expose EDT's predefined metadata items over MCP: **get / add / set**, through EDT's own
public model API, following the house plan/apply + token pattern.

## Scope

- Owner types (verified: exactly these expose `getPredefined()` in EDT 2025.2.5):
  `Catalog`, `ChartOfCharacteristicTypes`, `ChartOfAccounts`, `ChartOfCalculationTypes`.
  `ExchangePlan` has none in this model version.
- Nesting: Catalog and CoCT via `content`, CoA via `childItems`; CoCalcT items are flat
  (`base`/`leading`/`displaced` are cross-references, not containment — out of scope).
- First iteration: common fields `name`, `code`, `description`, `isFolder`, parent addressing.
  CoCT items additionally take `type` (a `TypeDescription` — verified on the interface);
  the type grammar is shared with `MetadataWriteGateway.parseType` via extraction.
  CoA accounting flags / ext-dimension types and CoCalcT base/leading lists: follow-up.
- Out of scope: delete, move/reparent, exchange plans.

## Tool surface

| Tool | Kind | Parameters |
|------|------|------------|
| `edt_predefined` | read | `projectName`, `ownerFqn`, optional `limit` (default 200, house `FindReferencesTool` convention; `<=0` = no cap); returns item tree with `total`/`truncated` |
| `edt_add_predefined` | write | `projectName`, `ownerFqn`, `name`, `parent` (slash path, optional), `code`, `description`, `isFolder`, `type` (CoCT only), `apply` |
| `edt_modify_predefined` | write | `projectName`, `ownerFqn`, `itemPath` (slash path incl. item name), `newName`, `code`, `description`, `isFolder`, `apply` |

Addressing: `ownerFqn` + slash path (`Folder/SubFolder/Item`). Names are sibling-scoped,
matched case-insensitively (house convention). Modify preserves the item's `id` UUID.

Read-side touch (DEFERRED to v2 after review): a bounded `predefinedSummary` in
`edt_metadata_details`. v1 mitigates discoverability by cross-referencing `edt_predefined`
in the new tools' descriptors and docs rows. No read-side file is touched in v1.

## Verified creation path (EDT public API, same kind the project already uses)

Evidence gathered from the installed EDT 2025.2.5 bundle pool (API inspection only,
clean-room compliant):

1. **EDT's own wizard creates items with raw EMF + UUID + BM attachment.**
   `com._1c.g5.v8.dt.md.ui.wizards.PredefinedItemWizard` (the mechanism behind the EDT
   editor's "add predefined item") references `MdClassFactory.create…`,
   `UUID.randomUUID()` → `setId`, and `preProcessBmIntegration(IBmTransaction, …)`.
   This is exactly the bridge's existing `addMember`/`attachMember` pattern
   (`MetadataWriteGateway`, enumValue path). No dedicated predefined-creation service exists.
2. **`IModelObjectFactory.create(EClass, IV8Project)` is generic** (`<T extends EObject>`,
   `com._1c.g5.v8.dt.core.model`) — it accepts predefined EClasses, not only MdObjects.
   The bridge already uses it for tabular sections; prefer it for version-aware defaults,
   fall back to the EMF package factory (existing `addMember` pattern).
3. **`com._1c.g5.v8.dt.md.PredefinedItemUtil` is public exported API**
   (`Export-Package: com._1c.g5.v8.dt.md`) and unifies the four owner types:
   - `getPredefined(EObject)`, `getItemsFeature(EObject)`, `getItemsContainer(EObject)`,
     `getPredefinedChildItems(EObject)` — container/nesting access without per-type branches;
   - `findPredefinedItemByName(EObject, String)`, `isPredefinedItemFolder(Object)`;
   - code rules straight from EDT: `getCodeType(BasicDbObject)`, `isNumberCode`, `isStringCode`,
     `getCodeLength`, `getCodeAllowedLength`, `isAutonumbering`, `isFixedStringCode`,
     `isNumberZeroLengthCode`, `getPredefinedItemCode(PredefinedItem)`;
   - `getDescriptionLength`, `isHierarchical`, `isHierarchyFoldersAndItems`, `getLevelCount`.
4. **Code values**: Catalog/CoCalcT codes are mcore `Value` (`StringValue`/`NumberValue`
   via `McoreFactory` — already imported by `MetadataWriteGateway`); CoCT/CoA codes are
   plain `String`. Which one applies is decided by `PredefinedItemUtil.getCodeType`.
5. **Serialization**: `ExportMdFilesSupport` (md.export.xml) writes `Predefined.xml`
   for the `Predefined` containment; the existing `mm.forceExport(dtProject, ownerFqn)`
   commit path covers it. Import side has matching `*PredefinedDataXmlFileReader`s.
6. **Dependency gap**: the bridge manifest does NOT yet require `com._1c.g5.v8.dt.md`
   (only `.compare`, `.extension`, `.refactoring`). Add it to `Require-Bundle`.

### Creation sequence (add, apply=true)

1. BM write task (`model.execute`, `AbstractBmTask` — house pattern).
2. Resolve owner: `tx.getTopObjectByFqn(ownerFqn)`; check type via `PredefinedItemUtil.getPredefined` support.
3. Container: `getPredefined()`; if null, create `CatalogPredefined`/… via factory and `setPredefined`.
4. Resolve parent path through `getPredefinedChildItems` (folder check via `isPredefinedItemFolder`).
5. Create item: `IModelObjectFactory.create(itemEClass, v8Project)` (fallback: package factory);
   `setId(UUID.randomUUID())`; set name/description/isFolder; code per `getCodeType`
   (string vs `McoreFactory` Value); CoCT: `setType(buildTypeDescription(...))`.
6. Attach to parent's items feature (`getItemsFeature`); re-check sibling name + tree-wide code conflict inside the transaction.
7. Commit → `mm.forceExport(dtProject, ownerFqn)` → EDT writes `Predefined.xml`.

Validation (dry-run and re-checked in the write task): name is a valid 1C identifier;
sibling name free; code unique across the whole tree; code kind/length per
`PredefinedItemUtil` (number vs string, `getCodeLength`, autonumbering rules);
description ≤ `getDescriptionLength`; parent exists and is a folder where hierarchy applies;
CoCT type parses and resolves.

## Diagrams

### Activity — add/modify call flow

```mermaid
flowchart TD
    Start([MCP client: tools/call]) --> Gate{McpServer.writeTokenGate<br/>token configured & valid?}
    Gate -- no --> Denied([error: token required])
    Gate -- yes --> Parse[Tool class: parse args]
    Parse --> Req{required args present?}
    Req -- no --> ArgErr([toolError: missing argument])
    Req -- yes --> Proj{project open &<br/>BM model available?}
    Proj -- no --> NoModel([ok=false: project/model unavailable])

    subgraph RO [executeReadonlyTask — validation]
        Proj -- yes --> Owner{owner resolved &<br/>supports predefined?}
        Owner -- no --> BadOwner[ok=false + message]
        Owner -- yes --> Locate{add: parent path resolves?<br/>modify: itemPath resolves?}
        Locate -- no --> BadPath[ok=false + message]
        Locate -- yes --> Validate[validate: identifier, sibling name,<br/>tree-wide code, code kind/length,<br/>description length, CoCT type]
        Validate --> Plan[build plan + properties]
    end

    Plan --> Ok{ok?}
    BadOwner --> Ok
    BadPath --> Ok
    Ok -- no --> Refuse([plan + message; apply requested → refused])
    Ok -- yes --> Apply{apply=true?}
    Apply -- no --> DryRun([dry-run plan, nothing written])

    subgraph RW [model.execute — write transaction]
        Apply -- yes --> Revalidate[re-resolve + re-check conflicts]
        Revalidate --> Conflict{still valid?}
        Conflict -- no --> Rollback([ok=false: nothing committed])
        Conflict -- yes --> Mutate[factory.create item, setId UUID,<br/>set fields, attach via getItemsFeature<br/>create container if null<br/>modify: set in place, preserve id]
        Mutate --> Commit[BM commit]
    end

    Commit --> Export[mm.forceExport → EDT writes Predefined.xml]
    Export --> Exported{export accepted?}
    Exported -- yes --> Done([applied=true: written + serialized])
    Exported -- no --> Warn([applied=true + WARNING: export not confirmed])
    Commit -. RuntimeException after commit .-> ExportFail([ok=false: model changed, export failed])
```

### Class diagram

```mermaid
classDiagram
    direction LR

    namespace mcp_existing {
        class McpServer {
            <<existing>>
            -writeTokenGate(isWrite, name)
            +toolsList()
            +toolsCall(name, args)
        }
    }

    namespace tools_new {
        class PredefinedTool {
            +name() "edt_predefined"
            +isWrite() false
            +descriptor() EN+RU
            +call(args) JSON
        }
        class AddPredefinedTool {
            +name() "edt_add_predefined"
            +isWrite() true
        }
        class ModifyPredefinedTool {
            +name() "edt_modify_predefined"
            +isWrite() true
        }
    }

    namespace edt_new {
        class PredefinedGateway {
            +getPredefined(project, ownerFqn) PredefinedResult
            +addPredefined(project, ownerFqn, name, parent, code, description, isFolder, type, apply) AddResult
            +modifyPredefined(project, ownerFqn, itemPath, newName, code, description, isFolder, apply) ModifyResult
            -walkPath(container, path) PredefinedItem
            -validateNameAndCode(...)
        }
        class PredefinedResult {
            +ok / ownerFqn / ownerType
            +items: List~ItemNode~
            +truncated: boolean
        }
        class ItemNode {
            +path / name / id / code / description
            +isFolder
            +children: List~ItemNode~
        }
        class AddResult {
            +ok / applied / plan / message
            +nameAvailable / codeAvailable
            +properties: Map
        }
        class ModifyResult {
            +ok / applied / plan / message
            +properties: Map
        }
    }

    namespace edt_existing {
        class MetadataReadGateway {
            <<existing, untouched in v1>>
        }
        class MetadataWriteGateway {
            <<existing>>
            typeDescriptionFor consumed as-is (shared entry point)
        }
    }

    namespace EDT_public_API {
        class PredefinedItemUtil {
            <<EDT, com._1c.g5.v8.dt.md>>
            +getPredefined(EObject)$
            +getItemsFeature(EObject)$
            +getPredefinedChildItems(EObject)$
            +isPredefinedItemFolder(Object)$
            +getCodeType(BasicDbObject)$
            +getCodeLength(BasicDbObject)$
            +getDescriptionLength(BasicDbObject)$
        }
        class IModelObjectFactory {
            <<EDT>>
            +create(EClass, IV8Project) T extends EObject
        }
        class IBmModelManager {
            <<EDT>>
            +forceExport(dtProject, fqn)
        }
        class MdClassFactory {
            <<EDT EMF>>
            +createCatalogPredefinedItem()
            +create...Predefined()
        }
        class McoreFactory {
            <<EDT EMF>>
            +createStringValue() / createNumberValue()
        }
        class PredefinedItem {
            <<EDT mdclass, EObject — NOT MdObject>>
            +id: UUID
            +name / description / code / isFolder
            +content / childItems
        }
    }

    McpServer --> PredefinedTool
    McpServer --> AddPredefinedTool : token gate
    McpServer --> ModifyPredefinedTool : token gate
    PredefinedTool --> PredefinedGateway
    AddPredefinedTool --> PredefinedGateway
    ModifyPredefinedTool --> PredefinedGateway
    PredefinedGateway --> PredefinedResult
    PredefinedGateway --> AddResult
    PredefinedGateway --> ModifyResult
    PredefinedResult *-- ItemNode
    PredefinedGateway --> PredefinedItemUtil : unified access + code rules
    PredefinedGateway --> IModelObjectFactory : create items
    PredefinedGateway --> MdClassFactory : fallback / containers
    PredefinedGateway --> McoreFactory : code Values
    PredefinedGateway --> IBmModelManager : commit + forceExport
    PredefinedItemUtil --> PredefinedItem
    PredefinedGateway --> MetadataWriteGateway : typeDescriptionFor (CoCT type)
```

## Affected files

- Create: `edt/PredefinedGateway.java`; `tools/PredefinedTool.java`, `tools/AddPredefinedTool.java`,
  `tools/ModifyPredefinedTool.java`; `tests/sdk/.../edt/PredefinedGatewayTest.java`.
- Modify: `META-INF/MANIFEST.MF` (add `com._1c.g5.v8.dt.md`), `mcp/McpServer.java`
  (fields, descriptors, dispatch, status-page `WRITE_TOOLS`), `core/ToolSets.java`
  (OUTSIDE, next to `edt_add_attribute`; its test fails until placed),
  `edt/GatewaySupport.java` + `MetadataWriteGateway.java` + `TemplateWriteGateway.java`
  (IDENT + normalizeOwnerFqn moved verbatim, delegates kept — micro-refactor, own commit).
  `MetadataWriteGateway.typeDescriptionFor` consumed as-is; `MetadataReadGateway` and
  `MetadataDetailsTool` NOT touched in v1 (summary deferred).
- Generated: `python/src/edt_bridge_mcp/tool_catalog.json` via `scripts/gen-tool-catalog.py`.
- Docs (RU/EN parity, `check_docs.py` gate): one row per tool in `docs/tools/read-metadata.md`
  and `docs/tools/write-objects.md` + `docs/ru/…`; `CHANGELOG.md` + `docs/ru/CHANGELOG.ru.md`;
  regenerate mirrors with `scripts/sync-docs.mjs`. Requires the `tooling-docs-writing` skill
  (currently unresolvable in this session — reported missing per AGENTS.md).

## Verification

- SDK tests (`scripts/test-sdk.ps1`, real EMF fixtures, mocked workspace boundary):
  tree rendering/paths, sibling name + tree-wide code conflicts, folder rules, container
  auto-creation, id preservation on modify, code kind/length rules, CoCT type.
- Core tests (`scripts/test-java.sh`): ToolSets placement test.
- Live EDT (house rule — no offline gateway suite): build → `dropins/` → headless restart →
  plan (`apply=false`) → apply → confirm `Predefined.xml` on disk; exercise all four owner types.
- Wrapper: `python -m pytest -q` + `check_docs.py`.

## Reuse audit — do not reinvent

### EDT exposed functionality (verified via javap on the 2025.2.5 pool)

`com._1c.g5.v8.dt.md.PredefinedItemUtil` (public, exported) supplies, beyond the accessors above:

| Need | EDT method — use instead of writing our own |
|------|---------------------------------------------|
| Owner supports predefined? | `isPredefinedSupports(Object)` |
| Can an item/folder be added here? | `isAddEnabledForSelectedPredefinedItem(BasicDbObject, Object, boolean)` |
| String code → correct Value/String for this owner | `mapStringToValue(String, BasicDbObject)` |
| Code normalization (fixed string / number / length) | `normalizeCode(boolean, boolean, int, String)` |
| Unique code / name generation | `generatePredefinedItemUniqueCode(BasicDbObject)`, `generatePredefinedItemUniqueName(BasicDbObject, boolean)` |
| Uniqueness checking applies? | `isCheckUnique(BasicDbObject)` |
| Field editable (support/adopted state)? | `canCodeEdit(EObject)`, `canDescriptionEdit(EObject)`, `canTypeDescriptionEdit(EObject)` |
| Find item by name | `findPredefinedItemByName(EObject, String)` |

Semantics of `isAddEnabledForSelectedPredefinedItem` and the return type of `mapStringToValue`
to be confirmed against live EDT during implementation (signatures verified, behaviour pinned
by the live verification task). `md.api.Predefined*Task` classes are container-property change
tasks — not item creation; not needed here. No predefined naming service exists in `md.naming`.

### Project codebase — reuse, not copies

| Need | Existing piece |
|------|----------------|
| RU→EN type prefix normalization | `core.MetadataObjectTypes.resolve` (already the basis of `normalizeOwnerFqn`) |
| Type grammar | **existing shared entry point** `MetadataWriteGateway.typeDescriptionFor(tx, spec, version, allowPlatformTypes[, baseReference])` (:3030/:3036, package-visible; already consumed by `FormWriteGateway` and `MetadataSettingsGateway:168`). Returns null on unparseable, readable throw on unresolvable. Consume as-is — NO extraction refactor (review finding: extraction would reinvent an existing sharing mechanism) |
| 1C identifier regex | `MetadataWriteGateway.IDENT` — extract to `GatewaySupport`; identical copy in `TemplateWriteGateway:74` delegates too; variants in `FormWriteGateway:132`, `BslRefactorGateway`, core `DcsEdit` stay untouched |
| Error causes, project version, type rendering | `GatewaySupport.describeCause / projectVersion / renderType` |
| Item creation | `IModelObjectFactory.create(EClass, IV8Project)` w/ EMF-factory fallback — the existing `addMember` pattern |
| Result shape | `AddAttrResult` conventions: `ok / applied / plan / message / properties`, conflicts list |
| Truncation reporting | `RefResult`/`FindReferencesTool` convention: caller `limit` (default 200, `<=0` = no cap) + `total`/`truncated` (NOT `BoundedRead` — that is a timeout wrapper for the status page) |
| Write gating / scope / arg normalization | `McpServer.writeTokenGate` + `WriteScope` + `ToolArguments.normalize` — server-level, no per-tool work |
| Tool placement | `ToolSets.OUTSIDE` next to `edt_add_attribute`; its core test fails until placed |
| Catalog | regenerate via `scripts/gen-tool-catalog.py` — never hand-edit `tool_catalog.json` |
| Tests | SDK fixture style of `MetadataAndFormRegressionTest`; runners `scripts/test-sdk.ps1`, `scripts/test-java.sh`; wrapper catalog-test pattern `python/tests/test_add_template_catalog.py` |

## Open items settled by this verification

- CoCT `type`: present on the interface; supported in v1 via the EXISTING shared
  `typeDescriptionFor` entry point (no extraction).
- Creation mechanism: no special service needed — EDT's own wizard uses factory + UUID + BM
  attachment, identical to the bridge's established pattern.
- Code validation rules come from EDT itself (`PredefinedItemUtil`), not invented heuristics.

## Review outcome (senior-reviewer pass, commit fb943e0)

Verdict: implement with changes, no redesign. Applied:
- CUT the `TypeGrammar` extraction — `typeDescriptionFor` already is the shared entry point.
- DEFER the `edt_metadata_details` summary to v2 (discoverability via descriptor/docs cross-refs).
- MERGE the IDENT/normalizeOwnerFqn micro-move into the read task (own refactor commit). 8 → 6 tasks.
- `edt_predefined` takes caller `limit` (default 200) instead of an invented 500 cap.
- Auto-code composition: `generatePredefinedItemUniqueCode` returns String → always pass through
  `mapStringToValue(generated, owner)` for Value-typed owners.
- Placement rules: deterministic folder/hierarchy checks primary (offline-testable);
  `isAddEnabledForSelectedPredefinedItem` (a UI-selection helper) as live cross-check only.
- Add result reports `itemPath` (round-trips into modify), not a pseudo-FQN label.
- `truncated` flag asserted offline via the Proxy fixture style; `ModifyResult` gains `ownerType`;
  changelog PR-link step (`scripts/changelog-link.py`) added to the docs task.
## Implementation state (offline execution, 2026-12-02)

Tasks 1–5 of the plan landed on `feat/predefined-data-tools`: `PredefinedGateway`
(read/add/modify), the three registered tools, regenerated catalog (105 tools), docs rows and
changelog EN/RU. SDK regression: `tests/sdk/.../PredefinedGatewayTest.java` (14 tests) plus the
existing gateway suites, core suite and the full wrapper suite green.

Task 6 (live verification) was NOT run: the only EDT installed on the execution machine is
2025.2.5+2, while the codebase compiles against a newer EDT API (the whole-bundle build fails on
pre-existing gateways). By explicit decision the work proceeded with a reduced offline gate
(subset compile against the 2025.2.5 pool with the released 0.59.0 jar as binary base). The live
checklist below remains open for a machine with the matching EDT.

### EDT semantics probed offline (2025.2.5 pool, black-box)

- `normalizeCode(boolean, boolean, int, String)` = `(isFixedStringCode, isNumberCode, length, code)`.
  Fixed-string codes are space-padded to length; number codes are NOT zero-padded in the model;
  overlength input is never truncated.
- Catalog EMF defaults: `codeType=NUMBER`, `codeAllowedLength=FIXED`, `checkUnique=false`.
- `findPredefinedItemByName` is top-level-only and case-sensitive — the gateway scans
  `getPredefinedChildItems` with `equalsIgnoreCase` for sibling checks instead.
- `canCodeEdit` offline is true only for STRING+VARIABLE code owners; `canDescriptionEdit` equals
  `descriptionLength > 0`. The live adopted/support-protected behavior still needs the live pin.
- `generatePredefinedItemUniqueCode` returns `""` offline in all probed cases; its live uniqueness
  semantics are unverified.
- `typeDescriptionFor`: reference specs resolve offline via the transaction; platform types
  (`Строка(N)` etc.) need the live `IEObjectProvider` registry.

### Open live checklist (Task 6)

1. Build against the matching EDT pool; sole jar in `dropins/`; headless restart; version check.
2. `edt_predefined` on existing items; exercise `limit`/`truncated`.
3. `edt_add_predefined` `apply=false` → plan; `apply=true` → item in model AND `Predefined.xml`
   on disk; confirm the WARNING wording path when export is not accepted (RF5).
4. Add/modify for ChartOfCharacteristicTypes (with `type`, including platform types),
   ChartOfAccounts, ChartOfCalculationTypes; pin `mapStringToValue` return handling and
   number-code normalization live (RF2); cross-check `isAddEnabledForSelectedPredefinedItem`
   against the deterministic rules and record any divergence here.
5. `edt_modify_predefined` preserves `id` live; adopted-object refusal behaves (RF3);
   `generatePredefinedItemUniqueCode` produces unique codes live.
6. Code edit on a plain NUMBER-code catalog succeeds live (offline acceptance is pinned only for
   STRING+VARIABLE owners, the one case `canCodeEdit` accepts offline). If `canCodeEdit` refuses
   NUMBER-code owners live, the gate needs a support-state check instead of `canCodeEdit` —
   record the divergence here before changing the gate.
