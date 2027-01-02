/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.edt;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.BiConsumer;
import java.util.function.Consumer;
import org.eclipse.core.filebuffers.FileBuffers;
import org.eclipse.core.filebuffers.ITextFileBuffer;
import org.eclipse.core.filebuffers.LocationKind;
import org.eclipse.core.resources.IContainer;
import org.eclipse.core.resources.IFile;
import org.eclipse.core.resources.IFolder;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.IResource;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.core.runtime.NullProgressMonitor;
import org.eclipse.emf.ecore.EObject;
import org.eclipse.swt.widgets.Display;
import org.eclipse.ui.IEditorInput;
import org.eclipse.ui.IEditorPart;
import org.eclipse.ui.IFileEditorInput;
import org.eclipse.ui.PlatformUI;
import org.eclipse.ui.part.MultiPageEditorPart;
import org.eclipse.ui.texteditor.ITextEditor;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.dt.core.operations.IProjectOperationApi;
import com._1c.g5.v8.dt.core.operations.ProjectPipelineJob;
import com._1c.g5.v8.dt.core.operations.model.IEditingContext;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.core.platform.IDtProject;
import com._1c.g5.v8.dt.core.platform.IResourceLookup;
import com._1c.g5.v8.dt.core.platform.IV8Project;
import com._1c.g5.v8.dt.core.platform.IV8ProjectManager;
import com._1c.g5.v8.dt.core.platform.IDerivedDataManagerProvider;
import com._1c.g5.v8.derived.IDerivedDataManager;
import com._1c.g5.v8.dt.dcs.model.settings.DataCompositionSettings;
import com._1c.g5.v8.dt.form.model.DynamicListExtInfo;
import com._1c.g5.v8.dt.form.model.Form;
import com._1c.g5.v8.dt.form.model.FormAttribute;
import com._1c.g5.v8.dt.htmldocument.model.HtmlDocument;
import com._1c.g5.v8.dt.htmldocument.model.HtmlDocumentFactory;
import com._1c.g5.v8.dt.htmldocument.model.HtmlDocumentPage;
import com._1c.g5.v8.dt.metadata.mdclass.BasicTemplate;
import com._1c.g5.v8.dt.metadata.mdclass.Language;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassPackage;
import com._1c.g5.v8.dt.metadata.mdclass.TemplateType;
import com._1c.g5.v8.dt.ui.editor.IDtEditor;
import com._1c.g5.v8.dt.ui.editor.IDtGranularEditorEmbeddedEditorPage;
import com._1c.g5.wiring.ServiceAccess;
import io.github.keyfire.edtbridge.core.DcsCheck;
import io.github.keyfire.edtbridge.core.ExactTextReplacement;
import io.github.keyfire.edtbridge.core.FormPropertyValues;
import io.github.keyfire.edtbridge.core.HtmlTemplatePagePlan;

/** Resolve one existing HTML locale through EDT and replace only its exact UTF-8 source. */
public final class HtmlTemplateGateway {
    /** How long a write waits for EDT to free the project before it answers busy. */
    static final long EXCLUSIVE_WAIT_MS = 15_000;
    /** How long a check waits for the UI thread. A modal dialog's event loop still runs it. */
    static final long UI_WAIT_MS = 30_000;

    /**
     * The language slot of a data composition schema: it has one content file and no locales, so the
     * schema calls pass this marker where an HTML call names a locale.
     */
    static final String SCHEMA = "schema";

    /** The language slot of a spreadsheet template: one Template.mxlx file, like the schema. */
    static final String SPREADSHEET = "spreadsheet";

    /** The language slot of a DynamicList's ListSettings.dcss file. */
    static final String LIST_SETTINGS = "listSettings";

    /**
     * How long the first resolve waits for the files of a template EDT has just created.
     * An accepted export runs asynchronously, so the model may contain the template before the files appear.
     */
    static final long CONTENT_FILE_WAIT_MS = 15_000;
    private static final long CONTENT_FILE_POLL_MS = 250;
    /**
     * How long after edt_add_template its content file is awaited. Only a template created a moment ago
     * can be waiting for its export; a template whose file is gone for another reason is refused at once,
     * so a caller trying one call after another does not lose the wait on each.
     */
    static final long RECENT_CREATION_MS = 120_000;
    private static final Map<String, Long> RECENTLY_CREATED = new ConcurrentHashMap<>();

    /** Called by edt_add_template: the content file of this template may still be on its way to disk. */
    static void noteCreated(String projectName, String fqn) {
        RECENTLY_CREATED.put(creationKey(projectName, fqn), System.nanoTime());
    }

    static boolean recentlyCreated(String projectName, String fqn) {
        String key = creationKey(projectName, fqn);
        Long at = RECENTLY_CREATED.get(key);
        if (at == null) return false;
        if (System.nanoTime() - at > TimeUnit.MILLISECONDS.toNanos(RECENT_CREATION_MS)) {
            RECENTLY_CREATED.remove(key, at);
            return false;
        }
        return true;
    }

    private static String creationKey(String projectName, String fqn) {
        return projectName + '\u0000' + fqn.toLowerCase(java.util.Locale.ROOT);
    }

    /** EDT is occupied by another operation; nothing was written and the call may be repeated. */
    static final class BusyException extends IllegalStateException {
        BusyException(String message) { super(message); }
    }

    /** A template file that the workspace does not have (yet); {@code file} is its handle when EDT knows it. */
    static final class ContentFileMissingException extends IllegalArgumentException {
        final transient IFile file;
        ContentFileMissingException(String message, IFile file) { super(message); this.file = file; }
    }

    record Target(String projectName, String templateFqn, String templateUuid, String templateType,
            String language, List<String> languages, Map<String, String> pagePaths, IFile file,
            IFile metadataFile, IFile documentFile, String documentPath, String documentFqn,
            List<String> projectLanguages) {
        Target {
            languages = List.copyOf(languages);
            pagePaths = Collections.unmodifiableMap(new LinkedHashMap<>(pagePaths));
            projectLanguages = projectLanguages == null ? List.of() : List.copyOf(projectLanguages);
        }
        Target(String projectName, String templateFqn, String templateUuid, String templateType,
                String language, List<String> languages, Map<String, String> pagePaths, IFile file,
                IFile metadataFile, IFile documentFile, String documentPath, String documentFqn) {
            this(projectName, templateFqn, templateUuid, templateType, language, languages, pagePaths,
                    file, metadataFile, documentFile, documentPath, documentFqn, List.of());
        }
        Target(String projectName, String templateFqn, String templateUuid, String templateType,
                String language, List<String> languages, Map<String, String> pagePaths, IFile file,
                IFile metadataFile, IFile documentFile) {
            this(projectName, templateFqn, templateUuid, templateType, language, languages, pagePaths,
                    file, metadataFile, documentFile,
                    documentFile == null ? null : documentFile.getProjectRelativePath().toPortableString(),
                    null, List.of());
        }
        String path() { return pagePaths.get(language); }
    }
    record Source(String text, long stamp, String charset) {}

    interface Access {
        Target resolve(String projectName, String fqn, String language) throws Exception;
        /** Resolve an HTML_DOCUMENT template without matching special schema/spreadsheet slot names. */
        default Target resolveHtml(String projectName, String fqn, String language) throws Exception {
            return resolve(projectName, fqn, language);
        }
        Source read(Target target) throws Exception;
        void requireSaved(Target target, String source) throws Exception;
        void requireWritable(Target target) throws Exception;
        /** Check writability of both the target language page file and Template.htmldoc before removal. */
        default void requireWritableForRemove(Target target) throws Exception {
            requireWritable(target);
        }
        /** Check writability of Template.htmldoc and verify the planned page file does not already exist. */
        default void requireWritableForAdd(Target target, String plannedPagePath) throws Exception {}
        void exclusive(Target target, Runnable operation) throws Exception;
        void write(Target target, byte[] bytes) throws Exception;
        /** Add the requested language page to the live BM HtmlDocument and create its UTF-8 file. */
        default String addLanguageInModelAndWorkspace(Target target, byte[] bytes) throws Exception {
            throw new UnsupportedOperationException("HTML language addition is unavailable");
        }
        /** Remove the selected language page from the live BM HtmlDocument and delete its workspace file. */
        default void removeLanguageInModelAndWorkspace(Target target) throws Exception {
            throw new UnsupportedOperationException("HTML language removal is unavailable");
        }
        /** Export the updated HtmlDocument (Template.htmldoc) to disk and wait for the export context. */
        default boolean exportHtmlDocument(Target target) throws Exception { return true; }
        /** Verify the deleted file is gone, Template.htmldoc exists, and return live remaining languages. */
        default List<String> verifyLanguageRemoved(Target target, List<String> expectedRemainingLanguages) throws Exception {
            return expectedRemainingLanguages;
        }
        /** Make a content file that is already on disk visible to the workspace; {@code file} may be null. */
        default void refresh(IFile file) throws Exception {}
        /**
         * Why EDT would not read this schema text into its model, with the place; null when it reads it. EDT
         * keeps the previous schema of a file it cannot read, with the previous problems, and builds that one.
         */
        default DcsCheck.Problem unreadableSchema(Target target, String text) { return null; }
        /** Wait until EDT has taken a written content file into its model and checked it; true when it has. */
        default boolean awaitTaken(Target target, long timeoutMs) { return true; }
    }

    public static final class AddResult {
        public boolean ok, found, applied, verified, applyPending, valid, writeAttempted, busy;
        public String projectName, templateFqn, templateUuid, templateType, language, path, documentPath, charset;
        public String hashPolicy = "sha256-utf8-exact";
        public String resultHash, sourceHash, message;
        public List<String> availableLanguages = new ArrayList<>();
        public List<String> projectLanguages = new ArrayList<>();
        public List<String> resultingLanguages = new ArrayList<>();
        public List<String> changes = new ArrayList<>();
        public Boolean exported, revalidated;
    }

    public static final class RemoveResult {
        public boolean ok, found, applied, verified, applyPending, valid, force, writeAttempted, busy;
        public String projectName, templateFqn, templateUuid, templateType, language, path, documentPath, charset;
        public String hashPolicy = "sha256-utf8-exact";
        public String sourceHash, message;
        public List<String> availableLanguages = new ArrayList<>();
        public List<String> remainingLanguages = new ArrayList<>();
        public List<String> changes = new ArrayList<>();
        public Boolean exported, revalidated;
    }

    public static final class Result {
        public boolean ok, found, applied, verified, unchanged, applyPending, valid, force, writeAttempted, busy;
        public String projectName, templateFqn, templateUuid, templateType, language, path, charset;
        public String hashPolicy = "sha256-utf8-exact";
        public String text, oldText, newText, sourceHash, resultHash, actualHash, errorCode, message;
        public List<String> availableLanguages = new ArrayList<>();
        /** What a data composition schema gets wrong: errors the build or the run would meet, and warnings. */
        public List<DcsCheck.Problem> problems;
        /** After a schema write: whether EDT has taken the new schema and checked it within the wait. */
        public Boolean revalidated;
    }

    private final Access access;
    private final long contentFileWaitMs;
    public HtmlTemplateGateway() { this(new EdtAccess()); }
    HtmlTemplateGateway(Access access) { this(access, CONTENT_FILE_WAIT_MS); }
    HtmlTemplateGateway(Access access, long contentFileWaitMs) {
        this.access = Objects.requireNonNull(access);
        this.contentFileWaitMs = contentFileWaitMs;
    }

    public Result read(String projectName, String fqn, String language) {
        Result result = new Result();
        try {
            requireArguments(projectName, fqn, language);
            Target target = resolveFirst(projectName, fqn, language);
            describe(result, target);
            Source source = access.read(target);
            access.requireSaved(target, source.text());
            requireSameSource(source, access.read(target));
            result.charset = source.charset();
            result.sourceHash = ExactTextReplacement.hash(source.text());
            result.text = source.text();
            result.valid = true;
            result.ok = true;
            result.message = "exact saved " + kind(language) + " source; UTF-8 hash includes any BOM and original line endings";
        } catch (Exception exception) {
            result.message = kind(language) + " template read refused or failed: " + cause(exception);
        }
        return result;
    }

    public Result replace(String projectName, String fqn, String language, String text, String expectedHash,
            boolean apply, boolean force) {
        Result result = new Result();
        result.force = force;
        try {
            requireArguments(projectName, fqn, language);
            if (text == null) throw new IllegalArgumentException("text is required; an empty string is allowed");
            ExactTextReplacement.encode(text);
            if (apply && (expectedHash == null || expectedHash.isBlank())) {
                throw new IllegalArgumentException("apply requires expectedHash from a current read or dry-run");
            }
            if (apply && !force) throw new IllegalArgumentException("apply requires force=true");
            Target target = resolveFirst(projectName, fqn, language);
            describe(result, target);
            Source source = access.read(target);
            access.requireSaved(target, source.text());
            requireSameSource(source, access.read(target));
            String currentHash = ExactTextReplacement.hash(source.text());
            if (expectedHash != null && !currentHash.equalsIgnoreCase(expectedHash)) {
                result.sourceHash = currentHash;
                result.actualHash = currentHash;
                result.errorCode = "hash_conflict";
            }
            var plan = ExactTextReplacement.plan(source.text(), text, expectedHash);
            access.requireWritable(target);
            result.charset = source.charset();
            result.oldText = plan.oldText(); result.newText = plan.newText();
            result.sourceHash = plan.sourceHash(); result.resultHash = plan.resultHash();
            result.unchanged = plan.unchanged(); result.valid = true;
            String unreadable = null;
            if (SCHEMA.equals(language) || LIST_SETTINGS.equals(language)) {
                // Checked as the build and EDT will read it, before anything is written: a text EDT
                // cannot read leaves the model on its previous state and problems.
                var inspection = LIST_SETTINGS.equals(language)
                        ? DcsCheck.inspectSettings(plan.newText())
                        : DcsCheck.inspect(plan.newText());
                result.problems = new ArrayList<>(inspection.problems());
                DcsCheck.Problem blocking;
                if (inspection.schemaXml()) {
                    blocking = access.unreadableSchema(target, plan.newText());
                    if (blocking != null) {
                        result.problems.add(0, blocking);
                    } else if (LIST_SETTINGS.equals(language)) {
                        blocking = result.problems.stream().filter(DcsCheck.Problem::error).findFirst().orElse(null);
                    }
                } else {
                    blocking = result.problems.get(0);
                }
                result.valid = result.problems.stream().noneMatch(DcsCheck.Problem::error);
                unreadable = blocking == null ? null : located(blocking);
            }
            if (!apply || plan.unchanged()) {
                result.ok = true;
                result.applyPending = !apply && !plan.unchanged();
                result.message = plan.unchanged() ? kind(language) + " source is unchanged; nothing written"
                        : "dry-run: exact " + kind(language) + " replacement validated; apply requires expectedHash and force=true"
                        + problemSummary(result.problems);
                return result;
            }
            if (unreadable != null) {
                String subject = LIST_SETTINGS.equals(language) ? "list settings" : "schema";
                throw new IllegalArgumentException("EDT would not read this " + subject
                        + " and would keep the previous one: " + unreadable + "; nothing was written");
            }
            Exception[] callbackFailure = {null};
            access.exclusive(target, () -> {
                try {
                    Target current = access.resolve(projectName, fqn, language);
                    requireSameTarget(target, current);
                    Source beforeWrite = access.read(current);
                    access.requireSaved(current, beforeWrite.text());
                    access.requireWritable(current);
                    requireSameSource(source, access.read(current));
                    result.writeAttempted = true;
                    access.write(current, ExactTextReplacement.encode(plan.newText()));
                    result.applied = true;
                    Source saved = access.read(current);
                    if (!plan.newText().equals(saved.text()) || !plan.resultHash().equals(ExactTextReplacement.hash(saved.text()))) {
                        throw new IllegalStateException("saved " + kind(language) + " source differs from the planned exact text");
                    }
                    requireSameTarget(target, access.resolve(projectName, fqn, language));
                    result.verified = true;
                } catch (Exception exception) {
                    callbackFailure[0] = exception;
                }
            });
            if (callbackFailure[0] != null) throw callbackFailure[0];
            if (!result.applied || !result.verified) {
                throw new IllegalStateException("exclusive " + kind(language) + " replacement did not complete and verify");
            }
            result.ok = true;
            if (SCHEMA.equals(language) || LIST_SETTINGS.equals(language)) {
                // EDT takes the file into its model and checks it again in the background: a report of problems
                // asked for right after the write sees the new schema/settings only once that is done.
                result.revalidated = access.awaitTaken(target, SCHEMA_TAKE_WAIT_MS);
                if (Boolean.TRUE.equals(result.revalidated)) {
                    // A marker older than this write that the check just finished did not renew is a leftover.
                    CheckedFiles.record(target.projectName(), target.path(), System.currentTimeMillis());
                }
            }
            result.message = SCHEMA.equals(language)
                    ? "exact schema source replaced and reread (new hash resultHash=" + plan.resultHash() + "); "
                            + (Boolean.TRUE.equals(result.revalidated)
                                    ? "EDT has taken the new schema and checked it"
                                    : "EDT takes the new schema in the background")
                            + "; Template.mdo metadata was left unchanged (schema file is up to date for build/dump)"
                            + problemSummary(result.problems)
                    : LIST_SETTINGS.equals(language)
                    ? "exact list settings source replaced and reread; " + (Boolean.TRUE.equals(result.revalidated)
                            ? "EDT has taken the new ListSettings.dcss and checked it" : "EDT takes the new ListSettings.dcss in the background")
                            + ", Form.form was not written" + problemSummary(result.problems)
                    : SPREADSHEET.equals(language)
                    ? "exact spreadsheet source replaced and reread; EDT reloads the template from the file, template metadata was not written"
                    : "exact HTML locale source replaced and reread; other locales and metadata were not written";
        } catch (Exception exception) {
            result.ok = false;
            result.busy = !result.writeAttempted && rootCause(exception) instanceof BusyException;
            result.message = (result.applied ? kind(language) + " source was written but verification failed: "
                    : result.writeAttempted ? kind(language) + " write failed; reread the template before retrying: "
                    : kind(language) + " template replacement refused or failed: ") + cause(exception);
        }
        return result;
    }

    /** Add one new language page to an existing HTML_DOCUMENT template and its entry in Template.htmldoc. */
    public AddResult addLanguage(String projectName, String fqn, String language, String text, boolean apply) {
        AddResult result = new AddResult();
        try {
            requireArguments(projectName, fqn, language);
            String effectiveText = text == null ? "" : text;
            byte[] encoded = ExactTextReplacement.encode(effectiveText);
            String plannedHash = ExactTextReplacement.hash(effectiveText);
            Target target = resolveFirstHtml(projectName, fqn, language);
            describeAdd(result, target);
            String plannedPath = HtmlTemplatePagePlan.predictPagePath(target.documentPath(), target.pagePaths(), language);
            result.path = plannedPath;
            var plan = HtmlTemplatePagePlan.planAdd(target.languages(), target.projectLanguages(),
                    language, plannedPath, target.documentPath(), plannedHash);
            access.requireSaved(target, null);
            access.requireWritableForAdd(target, plannedPath);
            result.charset = "UTF-8";
            result.resultHash = plan.resultHash();
            result.resultingLanguages = new ArrayList<>(plan.resultingLanguages());
            result.changes = new ArrayList<>(plan.plannedChanges());
            result.valid = true;
            if (!apply) {
                result.ok = true;
                result.applyPending = true;
                result.message = "dry-run: addition of HTML language page '" + language + "' validated; resulting languages: "
                        + plan.resultingLanguages();
                return result;
            }
            Exception[] callbackFailure = {null};
            String[] createdPath = {null};
            access.exclusive(target, () -> {
                try {
                    Target current = access.resolveHtml(projectName, fqn, language);
                    requireSameTarget(target, current);
                    access.requireSaved(current, null);
                    access.requireWritableForAdd(current, plannedPath);
                    HtmlTemplatePagePlan.planAdd(current.languages(), current.projectLanguages(),
                            language, plannedPath, current.documentPath(), plannedHash);
                    result.writeAttempted = true;
                    createdPath[0] = access.addLanguageInModelAndWorkspace(current, encoded);
                    result.applied = true;
                } catch (Exception exception) {
                    callbackFailure[0] = exception;
                }
            });
            if (callbackFailure[0] != null) throw callbackFailure[0];
            if (!result.applied) {
                throw new IllegalStateException("exclusive HTML language page addition did not complete");
            }
            if (createdPath[0] != null && !createdPath[0].isBlank()) {
                result.path = createdPath[0];
            }
            result.exported = access.exportHtmlDocument(target);
            if (!Boolean.TRUE.equals(result.exported)) {
                throw new IllegalStateException("HTML document export (Template.htmldoc) did not complete");
            }
            Target added = access.resolveHtml(projectName, fqn, language);
            if (!plan.resultingLanguages().equals(added.languages())) {
                throw new IllegalStateException("HTML languages after addition (" + added.languages()
                        + ") differ from expected (" + plan.resultingLanguages() + ")");
            }
            Source saved = access.read(added);
            String savedHash = ExactTextReplacement.hash(saved.text());
            if (!effectiveText.equals(saved.text()) || !plannedHash.equals(savedHash)) {
                throw new IllegalStateException("created HTML language page source differs from the planned exact text");
            }
            result.charset = saved.charset();
            result.sourceHash = savedHash;
            result.path = added.path();
            result.availableLanguages = new ArrayList<>(added.languages());
            result.resultingLanguages = new ArrayList<>(added.languages());
            result.verified = true;
            result.revalidated = access.awaitTaken(added, SCHEMA_TAKE_WAIT_MS);
            var appliedPlan = HtmlTemplatePagePlan.planAdd(target.languages(), target.projectLanguages(),
                    language, added.path(), target.documentPath(), plannedHash);
            result.changes = new ArrayList<>(appliedPlan.appliedChanges());
            result.ok = true;
            result.message = "HTML language page '" + language + "' added and verified; available languages: "
                    + added.languages() + "; other language files and template metadata were not written";
        } catch (Exception exception) {
            result.ok = false;
            result.busy = !result.writeAttempted && rootCause(exception) instanceof BusyException;
            result.message = (result.applied
                    ? "HTML language page was added in EDT, but export or verification failed: "
                    : result.writeAttempted
                            ? "HTML language page addition failed; reread the template before retrying: "
                            : "HTML language page addition refused or failed: ") + cause(exception);
        }
        return result;
    }

    /** Remove one existing language page of an HTML_DOCUMENT template and its entry in Template.htmldoc. */
    public RemoveResult removeLanguage(String projectName, String fqn, String language, String expectedHash,
            boolean apply, boolean force) {
        RemoveResult result = new RemoveResult();
        result.force = force;
        try {
            requireArguments(projectName, fqn, language);
            Target target = resolveFirstHtml(projectName, fqn, language);
            describeRemove(result, target);
            var basePlan = HtmlTemplatePagePlan.plan(target.languages(), language, target.path(), target.documentPath());
            Source source = access.read(target);
            access.requireSaved(target, source.text());
            requireSameSource(source, access.read(target));
            access.requireWritableForRemove(target);
            String sourceHash = ExactTextReplacement.hash(source.text());
            var plan = HtmlTemplatePagePlan.withVerifiedHash(basePlan, sourceHash, expectedHash);
            result.charset = source.charset();
            result.sourceHash = plan.sourceHash();
            result.remainingLanguages = new ArrayList<>(plan.remainingLanguages());
            result.changes = new ArrayList<>(plan.plannedChanges());
            result.valid = true;
            if (!apply) {
                result.ok = true;
                result.applyPending = true;
                result.message = "dry-run: removal of HTML language page '" + language + "' validated; remaining languages: "
                        + plan.remainingLanguages() + "; apply requires force=true";
                return result;
            }
            if (!force) {
                throw new IllegalArgumentException("apply requires force=true");
            }
            Exception[] callbackFailure = {null};
            access.exclusive(target, () -> {
                try {
                    Target current = access.resolveHtml(projectName, fqn, language);
                    requireSameTarget(target, current);
                    Source beforeDelete = access.read(current);
                    access.requireSaved(current, beforeDelete.text());
                    access.requireWritableForRemove(current);
                    requireSameSource(source, access.read(current));
                    var currentPlan = HtmlTemplatePagePlan.plan(current.languages(), language,
                            current.path(), current.documentPath());
                    HtmlTemplatePagePlan.withVerifiedHash(currentPlan,
                            ExactTextReplacement.hash(beforeDelete.text()), expectedHash);
                    result.writeAttempted = true;
                    access.removeLanguageInModelAndWorkspace(current);
                    result.applied = true;
                } catch (Exception exception) {
                    callbackFailure[0] = exception;
                }
            });
            if (callbackFailure[0] != null) throw callbackFailure[0];
            if (!result.applied) {
                throw new IllegalStateException("exclusive HTML language page removal did not complete");
            }
            result.exported = access.exportHtmlDocument(target);
            if (!Boolean.TRUE.equals(result.exported)) {
                throw new IllegalStateException("HTML document export (Template.htmldoc) did not complete");
            }
            List<String> actualRemaining = access.verifyLanguageRemoved(target, plan.remainingLanguages());
            if (!plan.remainingLanguages().equals(actualRemaining)) {
                throw new IllegalStateException("remaining HTML languages after removal (" + actualRemaining
                        + ") differ from expected (" + plan.remainingLanguages() + ")");
            }
            result.verified = true;
            result.revalidated = access.awaitTaken(target, SCHEMA_TAKE_WAIT_MS);
            result.remainingLanguages = new ArrayList<>(actualRemaining);
            result.changes = new ArrayList<>(plan.appliedChanges());
            result.ok = true;
            result.message = "HTML language page '" + language + "' removed and verified; remaining languages: "
                    + actualRemaining + "; other language files and template metadata were not written";
        } catch (Exception exception) {
            result.ok = false;
            result.busy = !result.writeAttempted && rootCause(exception) instanceof BusyException;
            result.message = (result.applied
                    ? "HTML language page was removed in EDT, but export or verification failed: "
                    : result.writeAttempted
                            ? "HTML language page removal failed; reread the template before retrying: "
                            : "HTML language page removal refused or failed: ") + cause(exception);
        }
        return result;
    }

    /** How long a schema write waits for EDT to take the new file into its model and check it. */
    static final long SCHEMA_TAKE_WAIT_MS = 30_000L;

    static String located(DcsCheck.Problem problem) {
        return problem.message() + (problem.line() > 0 ? " (line " + problem.line()
                + (problem.column() > 0 ? ", column " + problem.column() : "") + ")" : "");
    }

    /** "; the schema has N error(s): ...", or "" when it has none and no warning. */
    static String problemSummary(List<DcsCheck.Problem> problems) {
        if (problems == null || problems.isEmpty()) return "";
        List<String> errors = new ArrayList<>(), warnings = new ArrayList<>();
        for (DcsCheck.Problem problem : problems) (problem.error() ? errors : warnings).add(located(problem));
        StringBuilder sb = new StringBuilder();
        if (!errors.isEmpty()) sb.append("; the schema has ").append(errors.size()).append(" error(s): ")
                .append(String.join("; ", errors));
        if (!warnings.isEmpty()) sb.append("; warning(s): ").append(String.join("; ", warnings));
        return sb.toString();
    }

    /** The schema calls: the same exact read and replacement, addressed to the one schema file or ListSettings.dcss. */
    public Result readSchema(String projectName, String fqn) {
        return read(projectName, fqn, listSettingsLanguageOr(fqn, SCHEMA));
    }

    public Result replaceSchema(String projectName, String fqn, String text, String expectedHash,
            boolean apply, boolean force) {
        String language = listSettingsLanguageOr(fqn, SCHEMA);
        String effectiveText = (SCHEMA.equals(language) && text != null)
                ? io.github.keyfire.edtbridge.core.DcsEdit.escapeRawAmpersandsInQueries(text)
                : text;
        return replace(projectName, fqn, language, effectiveText, expectedHash, apply, force);
    }

    private static String listSettingsLanguageOr(String fqn, String fallback) {
        try {
            return FormPropertyValues.parseListSettingsTarget(fqn) != null ? LIST_SETTINGS : fallback;
        } catch (IllegalArgumentException invalid) {
            return LIST_SETTINGS;
        }
    }

    /** {@link #replaceSchema} with the additions applied to the saved schema, plus what they were. */
    public static final class EditResult {
        public boolean ok;
        public String error;
        public String hint;
        public String errorCode;
        public String message;
        public String sourceHash;
        public String resultHash;
        public String actualHash;
        public String batchHint;
        public List<String> plan = new ArrayList<>();
        public io.github.keyfire.edtbridge.core.TextChange change;
        public Result replacement;
    }

    private static final String DCS_BATCH_EXAMPLE =
            "edits: [{\"action\": \"setQuery\", \"dataSet\": \"НаборДанных1\", \"query\": \"...\"}, "
            + "{\"action\": \"addTotalField\", \"dataPath\": \"Сумма\", \"expression\": \"Сумма(Сумма)\"}, "
            + "{\"action\": \"addGrouping\", \"fields\": [\"Контрагент\"], \"includeDetails\": true}]";

    private static String dcsEditFailureHint(String detail) {
        String lower = detail == null ? "" : detail.toLowerCase(Locale.ROOT);
        if (lower.contains("designer layout")) {
            return "The schema is not in standard 1-tab designer layout; use edt_replace_dcs to replace the full schema XML.";
        }
        if (lower.contains("well-formed") || lower.contains("xml") || lower.contains("edt would not read")
                || lower.contains("wrong element")) {
            return "The resulting XML is invalid or rejected by EDT. Use setQuery for query text, verify XML "
                    + "escaping/element order, inspect the current schema with edt_read_dcs, and retry.";
        }
        return "Nothing was written. Inspect the current schema with edt_read_dcs, fix the failing operation in edits[], and retry.";
    }

    public EditResult editSchema(String projectName, String fqn, List<io.github.keyfire.edtbridge.core.DcsEdit.Operation> edits,
            String expectedHash, boolean apply) {
        EditResult edit = new EditResult();
        Result current = readSchema(projectName, fqn);
        if (!current.ok) {
            edit.replacement = current;
            edit.error = current.message;
            edit.hint = "Verify projectName and templateFqn with edt_metadata_objects or edt_read_dcs before retrying.";
            edit.message = current.message;
            return edit;
        }
        edit.sourceHash = current.sourceHash;
        if (apply && (expectedHash == null || expectedHash.isBlank())) {
            edit.errorCode = "hash_conflict";
            edit.actualHash = current.sourceHash;
            edit.batchHint = "Repeat with expectedHash=\"" + current.sourceHash + "\" and combine changes in one call: " + DCS_BATCH_EXAMPLE;
            edit.error = "apply requires expectedHash (current actualHash=\"" + current.sourceHash + "\")";
            edit.hint = edit.batchHint;
            edit.message = edit.error + ". " + edit.batchHint;
            return edit;
        }
        if (apply && !current.sourceHash.equalsIgnoreCase(expectedHash.trim())) {
            edit.errorCode = "hash_conflict";
            edit.actualHash = current.sourceHash;
            edit.batchHint = "Repeat with expectedHash=\"" + current.sourceHash + "\" and combine multiple changes in one edits batch: "
                    + DCS_BATCH_EXAMPLE;
            edit.error = "hash_conflict: expectedHash does not match current schema (actualHash=\"" + current.sourceHash + "\")";
            edit.hint = edit.batchHint;
            edit.message = edit.error + ". " + edit.batchHint;
            return edit;
        }
        try {
            var planned = io.github.keyfire.edtbridge.core.DcsEdit.apply(current.text, edits);
            edit.plan = new ArrayList<>(planned.plan());
            edit.change = io.github.keyfire.edtbridge.core.TextChange.of(current.text, planned.text());
            Result replaced = replaceSchema(projectName, fqn, planned.text(),
                    apply ? expectedHash : current.sourceHash, apply, apply);
            // The full texts are already on disk and in the change; the answer stays short.
            replaced.oldText = null;
            replaced.newText = null;
            edit.replacement = replaced;
            edit.sourceHash = replaced.sourceHash != null ? replaced.sourceHash : current.sourceHash;
            edit.resultHash = replaced.resultHash;
            if (!replaced.ok && "hash_conflict".equals(replaced.errorCode)) {
                edit.errorCode = "hash_conflict";
                edit.actualHash = replaced.actualHash != null ? replaced.actualHash : edit.sourceHash;
                edit.batchHint = "Repeat with expectedHash=\"" + edit.actualHash
                        + "\" and combine multiple changes in one edits batch: " + DCS_BATCH_EXAMPLE;
            }
            edit.ok = replaced.ok;
            if (!replaced.ok) {
                edit.error = replaced.message;
                edit.hint = edit.batchHint != null ? edit.batchHint : dcsEditFailureHint(replaced.message);
            }
            edit.message = !replaced.ok
                    ? (edit.batchHint != null ? replaced.message + " " + edit.batchHint : replaced.message)
                    : apply ? "schema written (new hash resultHash=" + replaced.resultHash + "): "
                            + String.join("; ", edit.plan)
                            + (Boolean.TRUE.equals(replaced.revalidated) ? "; EDT has taken it and checked it" : "")
                            + problemSummary(replaced.problems)
                    : "dry-run: " + String.join("; ", edit.plan) + "; apply with expectedHash=" + replaced.sourceHash
                            + problemSummary(replaced.problems);
        } catch (IllegalArgumentException refusal) {
            edit.ok = false;
            edit.error = refusal.getMessage();
            edit.hint = dcsEditFailureHint(refusal.getMessage());
            edit.message = "nothing written: " + refusal.getMessage();
        }
        return edit;
    }

    /** The spreadsheet calls: the exact read and replacement of the one Template.mxlx file. */
    public Result readSpreadsheet(String projectName, String fqn) {
        return read(projectName, fqn, SPREADSHEET);
    }

    public Result replaceSpreadsheet(String projectName, String fqn, String text, String expectedHash,
            boolean apply, boolean force) {
        return replace(projectName, fqn, SPREADSHEET, text, expectedHash, apply, force);
    }

    /**
     * The first resolve of a read or a replacement. For a template that edt_add_template just created,
     * retry a missing resource until it appears or the wait ends. Return other refusals immediately.
     */
    private Target resolveFirst(String projectName, String fqn, String language) throws Exception {
        boolean content = recentlyCreated(projectName, fqn);
        long started = System.nanoTime();
        while (true) {
            try {
                return access.resolve(projectName, fqn, language);
            } catch (Exception exception) {
                ContentFileMissingException missing = missingContent(exception);
                if (!content || missing == null) throw exception;
                long waited = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started);
                if (waited >= contentFileWaitMs) {
                    throw new ContentFileMissingException(missing.getMessage() + " (waited " + waited
                            + " ms for EDT to write it)", missing.file);
                }
                access.refresh(missing.file);
                try {
                    Thread.sleep(Math.min(CONTENT_FILE_POLL_MS, Math.max(1, contentFileWaitMs - waited)));
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    throw interrupted;
                }
            }
        }
    }

    private Target resolveFirstHtml(String projectName, String fqn, String language) throws Exception {
        boolean content = recentlyCreated(projectName, fqn);
        long started = System.nanoTime();
        while (true) {
            try {
                return access.resolveHtml(projectName, fqn, language);
            } catch (Exception exception) {
                ContentFileMissingException missing = missingContent(exception);
                if (!content || missing == null) throw exception;
                long waited = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started);
                if (waited >= contentFileWaitMs) {
                    throw new ContentFileMissingException(missing.getMessage() + " (waited " + waited
                            + " ms for EDT to write it)", missing.file);
                }
                access.refresh(missing.file);
                try {
                    Thread.sleep(Math.min(CONTENT_FILE_POLL_MS, Math.max(1, contentFileWaitMs - waited)));
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    throw interrupted;
                }
            }
        }
    }

    private static ContentFileMissingException missingContent(Throwable exception) {
        for (Throwable cause = exception; cause != null; cause = cause.getCause() == cause ? null : cause.getCause()) {
            if (cause instanceof ContentFileMissingException missing) return missing;
        }
        return null;
    }

    private static String kind(String language) {
        return SCHEMA.equals(language) ? "schema"
                : LIST_SETTINGS.equals(language) ? "list settings"
                : SPREADSHEET.equals(language) ? "spreadsheet" : "HTML";
    }

    private static void requireArguments(String projectName, String fqn, String language) {
        if (projectName == null || projectName.isBlank() || fqn == null || fqn.isBlank()
                || language == null || language.isBlank()) {
            throw new IllegalArgumentException("projectName, templateFqn and explicit language are required");
        }
        if (!projectName.equals(projectName.strip()) || !fqn.equals(fqn.strip()) || !language.equals(language.strip())) {
            throw new IllegalArgumentException("projectName, templateFqn and language must not have surrounding whitespace");
        }
    }

    private static void describe(Result result, Target target) {
        result.found = true;
        result.projectName = target.projectName(); result.templateFqn = target.templateFqn();
        result.templateUuid = target.templateUuid(); result.templateType = target.templateType();
        result.language = target.language(); result.availableLanguages = target.languages(); result.path = target.path();
    }

    private static void describeAdd(AddResult result, Target target) {
        result.found = true;
        result.projectName = target.projectName(); result.templateFqn = target.templateFqn();
        result.templateUuid = target.templateUuid(); result.templateType = target.templateType();
        result.language = target.language();
        result.availableLanguages = new ArrayList<>(target.languages());
        result.projectLanguages = new ArrayList<>(target.projectLanguages());
        result.documentPath = target.documentPath();
    }

    private static void describeRemove(RemoveResult result, Target target) {
        result.found = true;
        result.projectName = target.projectName(); result.templateFqn = target.templateFqn();
        result.templateUuid = target.templateUuid(); result.templateType = target.templateType();
        result.language = target.language();
        result.availableLanguages = new ArrayList<>(target.languages());
        result.path = target.path();
        result.documentPath = target.documentPath();
    }

    private static void requireSameTarget(Target planned, Target current) {
        if (!planned.equals(current)) throw new IllegalArgumentException("template identity or locale mapping changed; repeat the dry-run");
    }

    private static void requireSameSource(Source planned, Source current) {
        if (!planned.equals(current)) {
            throw new IllegalArgumentException("template source, encoding or file revision changed; repeat the read or dry-run");
        }
    }

    static BasicTemplate resolveTemplate(IBmTransaction transaction, String fqn) {
        String[] segments = fqn.split("\\.", -1);
        if (segments.length < 2 || segments.length % 2 != 0) throw new IllegalArgumentException("invalid templateFqn: " + fqn);
        for (String segment : segments) {
            if (segment.isBlank() || !segment.equals(segment.strip())) throw new IllegalArgumentException("invalid templateFqn: " + fqn);
        }
        EObject indexed = transaction.getTopObjectByFqn(fqn);
        if (indexed instanceof BasicTemplate template && !template.eIsProxy()) return template;
        var object = MetadataWriteGateway.resolveMetadataTarget(transaction, fqn);
        if (!(object instanceof BasicTemplate template) || template.eIsProxy()) {
            throw new IllegalArgumentException("existing common or nested template not found: " + fqn);
        }
        return template;
    }

    static HtmlDocumentPage selectPage(BasicTemplate template, String language) {
        if (language == null || language.isBlank()) throw new IllegalArgumentException("an explicit existing language is required");
        if (template == null || template.getTemplateType() != TemplateType.HTML_DOCUMENT
                || !(template.getTemplate() instanceof HtmlDocument document) || document.eIsProxy()) {
            throw new IllegalArgumentException("template must be an existing resolved HTML_DOCUMENT");
        }
        List<String> languages = new ArrayList<>();
        HtmlDocumentPage selected = null;
        for (var page : document.getPages()) {
            String lang = page.getLang();
            if (page.eIsProxy() || lang == null || lang.isBlank()
                    || languages.stream().anyMatch(existing -> existing.equalsIgnoreCase(lang))) {
                throw new IllegalArgumentException("template has an unresolved, empty or duplicate locale");
            }
            languages.add(lang);
            if (language.equals(lang)) selected = page;
        }
        if (selected == null) throw new IllegalArgumentException("language not found: " + language + "; available languages: " + languages);
        return selected;
    }

    static String bufferProblem(ITextFileBuffer buffer, String source) {
        if (buffer == null) return null;
        if (buffer.isDirty()) return "save the template text editor before replacement";
        if (!buffer.isSynchronized()) return "template text buffer is out of sync with its file";
        if (buffer.getStatus() != null && !buffer.getStatus().isOK()) return "template text buffer has an unresolved status";
        if (source != null) {
            var document = buffer.getDocument();
            String text = document == null ? null : document.get();
            if (!source.equals(text) && !(source.startsWith("\ufeff") && source.substring(1).equals(text))) {
                return "clean template text buffer differs from saved source";
            }
        }
        return null;
    }

    static void rollbackAddedPage(HtmlDocument document, String language) {
        if (document == null || language == null) return;
        document.getPages().removeIf(page -> language.equals(page.getLang()));
    }

    static void restoreRemovedPage(HtmlDocument document, String language, int index) {
        if (document == null || language == null) return;
        for (var existing : document.getPages()) {
            if (language.equalsIgnoreCase(existing.getLang())) {
                return;
            }
        }
        HtmlDocumentPage restored = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage();
        restored.setLang(language);
        int position = Math.min(Math.max(0, index), document.getPages().size());
        document.getPages().add(position, restored);
    }

    static String createPageFileWithRollback(IFile pageFile, byte[] bytes, Runnable rollbackModel) throws Exception {
        boolean fileCreated = false;
        try {
            createFolders(pageFile.getParent());
            pageFile.refreshLocal(IResource.DEPTH_ZERO, new NullProgressMonitor());
            boolean existsOnDisk = pageFile.getLocation() != null && pageFile.getLocation().toFile().exists();
            if (pageFile.exists() || existsOnDisk) {
                throw new IllegalStateException("HTML language page file already exists on disk: "
                        + pageFile.getProjectRelativePath().toPortableString());
            }
            pageFile.create(new ByteArrayInputStream(bytes), false, new NullProgressMonitor());
            fileCreated = true;
            if (!StandardCharsets.UTF_8.name().equalsIgnoreCase(pageFile.getCharset())) {
                pageFile.setCharset(StandardCharsets.UTF_8.name(), new NullProgressMonitor());
            }
            return pageFile.getProjectRelativePath().toPortableString();
        } catch (Exception | Error failure) {
            if (fileCreated) {
                try {
                    pageFile.delete(true, false, new NullProgressMonitor());
                } catch (Exception | Error cleanup) {
                    failure.addSuppressed(cleanup);
                }
            }
            if (rollbackModel != null) {
                try {
                    rollbackModel.run();
                } catch (Exception | Error rollbackFailure) {
                    failure.addSuppressed(rollbackFailure);
                }
            }
            throw failure;
        }
    }

    static void deletePageFileWithRollback(IFile pageFile, IFile documentFile, Runnable rollbackModel) throws Exception {
        try {
            pageFile.delete(false, true, new NullProgressMonitor());
        } catch (Exception | Error failure) {
            if (rollbackModel != null) {
                try {
                    rollbackModel.run();
                } catch (Exception | Error rollbackFailure) {
                    failure.addSuppressed(rollbackFailure);
                }
            }
            throw failure;
        }
        // When pages live in per-language subfolders (distinct from Template.htmldoc's folder), remove an empty subfolder.
        if (pageFile.getParent() instanceof IFolder folder
                && documentFile != null
                && !folder.equals(documentFile.getParent())
                && folder.exists()
                && folder.members().length == 0) {
            folder.delete(false, true, new NullProgressMonitor());
        }
    }

    private static void createFolders(IContainer container) throws Exception {
        if (container instanceof IFolder folder && !folder.exists()) {
            createFolders(folder.getParent());
            folder.refreshLocal(IResource.DEPTH_ZERO, new NullProgressMonitor());
            if (!folder.exists()) folder.create(IResource.FORCE, true, new NullProgressMonitor());
        }
    }

    static void requireContextSaved(IEditingContext context) {
        if (context != null && (context.isDisposed() || context.isDirty())) {
            throw new IllegalArgumentException("save the template metadata/editor context before replacement");
        }
    }

    private static final class EdtAccess implements Access {
        public Target resolve(String projectName, String fqn, String language) {
            return resolveInternal(projectName, fqn, language, true, true);
        }

        @Override
        public Target resolveHtml(String projectName, String fqn, String language) {
            return resolveInternal(projectName, fqn, language, false, false);
        }

        private static Target resolveInternal(String projectName, String fqn, String language,
                boolean allowSpecialSlots, boolean requireMatchedLanguage) {
            IProject project = project(projectName);
            IBmModelManager models = ServiceAccess.get(IBmModelManager.class);
            var model = models == null ? null : models.getModel(project);
            if (model == null) throw new IllegalStateException("EDT model is not loaded: " + projectName);
            IProjectOperationApi operations = operations();
            IResourceLookup lookup = FormWriteGateway.coreService(IResourceLookup.class);
            if (lookup == null) throw new IllegalStateException("EDT resource lookup is unavailable");
            return model.executeReadonlyTask(new AbstractBmTask<Target>("edt-bridge.htmlTemplate.resolve") {
                @Override public Target execute(IBmTransaction transaction, IProgressMonitor monitor) {
                    if (LIST_SETTINGS.equals(language)) {
                        return listSettingsTarget(projectName, fqn, transaction, project, operations, lookup);
                    }
                    BasicTemplate template = resolveTemplate(transaction, fqn);
                    if (allowSpecialSlots && (SCHEMA.equals(language) || SPREADSHEET.equals(language))) {
                        return contentTarget(projectName, fqn, template, project, operations, lookup, language);
                    }
                    if (template == null || template.getTemplateType() != TemplateType.HTML_DOCUMENT
                            || !(template.getTemplate() instanceof HtmlDocument document) || document.eIsProxy()) {
                        throw new IllegalArgumentException("template must be an existing resolved HTML_DOCUMENT");
                    }
                    HtmlDocumentPage selected = null;
                    if (requireMatchedLanguage) {
                        selected = selectPage(template, language);
                    }
                    if (template.getUuid() == null) throw new IllegalArgumentException("template UUID is unavailable");
                    requireContextSaved(operations.getExistingContext(template));
                    requireContextSaved(operations.getExistingContext(document));
                    List<String> languages = new ArrayList<>();
                    List<IFile> pageFiles = new ArrayList<>();
                    Map<String, String> paths = new LinkedHashMap<>();
                    for (var page : document.getPages()) {
                        String lang = page.getLang();
                        if (page.eIsProxy() || lang == null || lang.isBlank()
                                || languages.stream().anyMatch(existing -> existing.equalsIgnoreCase(lang))) {
                            throw new IllegalArgumentException("template has an unresolved, empty or duplicate locale");
                        }
                        IFile file = page.getFile();
                        requireFile(projectName, file);
                        if (pageFiles.contains(file)) throw new IllegalArgumentException("template locales share one source file");
                        pageFiles.add(file);
                        languages.add(lang);
                        paths.put(lang, file.getProjectRelativePath().toPortableString());
                        if (selected == null && language.equals(lang)) {
                            selected = page;
                        }
                    }
                    IFile file = selected == null ? null : selected.getFile();
                    IFile metadata = lookup.getPlatformResource(template);
                    if (metadata == null || !project.equals(metadata.getProject())) {
                        throw new IllegalStateException("template metadata resource does not belong to the requested project");
                    }
                    requireFile(projectName, metadata);
                    IFile documentFile = lookup.getPlatformResource(document);
                    if (documentFile != null) requireFile(projectName, documentFile);
                    String documentPath = documentFile == null ? null : documentFile.getProjectRelativePath().toPortableString();
                    String documentFqn = (document instanceof IBmObject bm) ? bm.bmGetFqn() : null;
                    if (documentFqn == null || documentFqn.isBlank()) {
                        var fqnGenerator = FormWriteGateway.topObjectFqnGenerator();
                        if (fqnGenerator != null) {
                            documentFqn = fqnGenerator.generateExternalPropertyFqn(template,
                                    MdClassPackage.Literals.BASIC_TEMPLATE__TEMPLATE);
                        }
                    }
                    List<String> configuredLanguages = projectLanguages(project);
                    return new Target(projectName, fqn, template.getUuid().toString(), template.getTemplateType().getLiteral(),
                            language, languages, paths, file, metadata, documentFile, documentPath, documentFqn,
                            configuredLanguages);
                }
            });
        }

        private static List<String> projectLanguages(IProject project) {
            List<String> codes = new ArrayList<>();
            try {
                IV8ProjectManager manager = FormWriteGateway.coreService(IV8ProjectManager.class);
                IV8Project v8Project = manager == null ? null : manager.getProject(project);
                if (v8Project != null && v8Project.getLanguages() != null) {
                    for (Language lang : v8Project.getLanguages()) {
                        String code = lang == null ? null : lang.getLanguageCode();
                        if (code != null && !code.isBlank() && !codes.contains(code)) {
                            codes.add(code);
                        }
                    }
                }
            } catch (RuntimeException ignored) {
                // Fall back to empty list when V8 project metadata is unavailable.
            }
            return codes;
        }

        /**
         * A data composition schema and a spreadsheet keep their whole content in one file next to
         * the template metadata ({@code Template.dcs}, {@code Template.mxlx}), in the designer XML;
         * that file is the text.
         */
        private static Target contentTarget(String projectName, String fqn, BasicTemplate template, IProject project,
                IProjectOperationApi operations, IResourceLookup lookup, String language) {
            TemplateType expected = SCHEMA.equals(language) ? TemplateType.DATA_COMPOSITION_SCHEMA
                    : TemplateType.SPREADSHEET_DOCUMENT;
            if (template.getTemplateType() != expected) {
                throw new IllegalArgumentException("template must be an existing resolved " + expected.getName()
                        + "; this one is " + template.getTemplateType().getName());
            }
            if (template.getTemplate() == null || template.getTemplate().eIsProxy()) {
                // EDT unloads the content when its file is removed or cannot be read.
                throw new IllegalArgumentException("the " + expected.getName() + " content of the template is not "
                        + "loaded in EDT; check that its file exists and is valid, then refresh the project");
            }
            if (template.getUuid() == null) throw new IllegalArgumentException("template UUID is unavailable");
            requireContextSaved(operations.getExistingContext(template));
            requireContextSaved(operations.getExistingContext(template.getTemplate()));
            IFile file = lookup.getPlatformResource(template.getTemplate());
            requireFile(projectName, file);
            IFile metadata = lookup.getPlatformResource(template);
            if (metadata == null || !project.equals(metadata.getProject())) {
                throw new IllegalStateException("template metadata resource does not belong to the requested project");
            }
            requireFile(projectName, metadata);
            String path = file.getProjectRelativePath().toPortableString();
            return new Target(projectName, fqn, template.getUuid().toString(), template.getTemplateType().getLiteral(),
                    language, List.of(language), Map.of(language, path), file, metadata, null);
        }

        private static Target listSettingsTarget(String projectName, String fqn, IBmTransaction transaction,
                IProject project, IProjectOperationApi operations, IResourceLookup lookup) {
            String[] parsed = FormPropertyValues.parseListSettingsTarget(fqn);
            if (parsed == null) {
                throw new IllegalArgumentException("invalid dynamic-list settings target: " + fqn);
            }
            String formFqn = parsed[0];
            String attrName = parsed[1];
            Form form = FormWriteGateway.resolveForm(transaction, formFqn);
            if (form == null) {
                throw new IllegalArgumentException("form not found: " + formFqn);
            }
            FormAttribute attr = null;
            for (FormAttribute candidate : form.getAttributes()) {
                if (attrName.equalsIgnoreCase(candidate.getName())) {
                    attr = candidate;
                    break;
                }
            }
            if (attr == null) {
                throw new IllegalArgumentException("form attribute not found: " + attrName + " on " + formFqn);
            }
            if (!(attr.getExtInfo() instanceof DynamicListExtInfo extInfo)) {
                throw new IllegalArgumentException("attribute \"" + attr.getName() + "\" is not a DynamicList");
            }
            DataCompositionSettings settings = extInfo.getListSettings();
            if (settings == null || settings.eIsProxy()) {
                throw new IllegalArgumentException("DynamicList attribute \"" + attr.getName()
                        + "\" has no ListSettings.dcss loaded in EDT; modify or save the form first");
            }
            requireContextSaved(operations.getExistingContext(form));
            requireContextSaved(operations.getExistingContext(settings));
            IFile file = lookup.getPlatformResource(settings);
            requireFile(projectName, file);
            IFile formFile = lookup.getPlatformResource(form);
            if (formFile != null && project.equals(formFile.getProject())) {
                requireFile(projectName, formFile);
            } else {
                formFile = file;
            }
            String uuid = form.getMdForm() != null && form.getMdForm().getUuid() != null
                    ? form.getMdForm().getUuid().toString() : "";
            String path = file.getProjectRelativePath().toPortableString();
            return new Target(projectName, fqn, uuid, "LIST_SETTINGS", LIST_SETTINGS,
                    List.of(LIST_SETTINGS), Map.of(LIST_SETTINGS, path), file, formFile, null);
        }

        public Source read(Target target) throws Exception {
            IFile file = target.file();
            requireFile(target.projectName(), file);
            String charset = file.getCharset();
            ExactTextReplacement.requireUtf8(charset);
            long stamp = file.getModificationStamp();
            String text;
            try (var input = file.getContents()) { text = ExactTextReplacement.decode(input.readAllBytes()); }
            if (stamp != file.getModificationStamp()) throw new IllegalArgumentException("template changed while being read");
            return new Source(text, stamp, charset);
        }

        public void requireSaved(Target target, String source) {
            onWorkbench(() -> {
                Target current = TemplateType.HTML_DOCUMENT.getLiteral().equals(target.templateType())
                        ? resolveHtml(target.projectName(), target.templateFqn(), target.language())
                        : resolve(target.projectName(), target.templateFqn(), target.language());
                requireSameTarget(target, current);
                for (IFile file : files(target)) {
                    requireBuffersSaved(file, file.equals(target.file()) ? source : null);
                }
                if (!PlatformUI.isWorkbenchRunning()) return;
                IResourceLookup lookup = FormWriteGateway.coreService(IResourceLookup.class);
                for (var window : PlatformUI.getWorkbench().getWorkbenchWindows()) {
                    for (var page : window.getPages()) {
                        for (var reference : page.getEditorReferences()) {
                            IEditorPart editor = reference.getEditor(false);
                            try {
                                IEditorInput input = editor == null ? reference.getEditorInput() : editor.getEditorInput();
                                boolean matching = matchesFile(input, target);
                                if (editor instanceof IDtEditor<?> dt && dt.getModel() instanceof BasicTemplate template
                                        && target.templateUuid().equals(String.valueOf(template.getUuid()))) {
                                    IProject modelProject = lookup == null ? null : lookup.getProject(template);
                                    if (modelProject == null) throw new IllegalArgumentException("cannot determine template editor project");
                                    matching |= target.projectName().equals(modelProject.getName());
                                }
                                if (matching) {
                                    if (reference.isDirty()) throw new IllegalArgumentException("save the template editor before replacement");
                                    if (editor != null) requireEditorSaved(editor, Collections.newSetFromMap(new IdentityHashMap<>()));
                                }
                            } catch (org.eclipse.ui.PartInitException exception) {
                                throw new IllegalStateException("cannot verify an existing editor input", exception);
                            }
                        }
                    }
                }
            });
        }

        public void exclusive(Target target, Runnable operation) {
            // EDT's own jobs take the project operation first and then wait for the UI thread, for example
            // an infobase update asking a question. Taking the locks in the opposite order deadlocks, so the
            // operation is awaited here, off the UI thread and with a deadline, and checks inside it are bounded.
            if (PlatformUI.isWorkbenchRunning() && Display.getCurrent() != null) {
                throw new BusyException("a template write cannot wait for an EDT project operation on the UI thread");
            }
            IProject project = project(target.projectName());
            performBounded((run, monitor) -> operations().performExclusiveOperation(run, ProjectPipelineJob.BUILD,
                    monitor, project), operation, EXCLUSIVE_WAIT_MS);
        }

        public void requireWritable(Target target) {
            requireFile(target.projectName(), target.file());
            var attributes = target.file().getResourceAttributes();
            if (attributes != null && attributes.isReadOnly()) throw new IllegalArgumentException("template file is read-only");
        }

        @Override
        public void requireWritableForRemove(Target target) {
            requireWritable(target);
            if (target.documentFile() == null) {
                throw new IllegalArgumentException("HTML document resource (Template.htmldoc) is unavailable");
            }
            requireFile(target.projectName(), target.documentFile());
            var docAttributes = target.documentFile().getResourceAttributes();
            if (docAttributes != null && docAttributes.isReadOnly()) {
                throw new IllegalArgumentException("HTML document file (Template.htmldoc) is read-only");
            }
        }

        @Override
        public void requireWritableForAdd(Target target, String plannedPagePath) throws Exception {
            if (target.documentFile() == null) {
                throw new IllegalArgumentException("HTML document resource (Template.htmldoc) is unavailable");
            }
            requireFile(target.projectName(), target.documentFile());
            var docAttributes = target.documentFile().getResourceAttributes();
            if (docAttributes != null && docAttributes.isReadOnly()) {
                throw new IllegalArgumentException("HTML document file (Template.htmldoc) is read-only");
            }
            if (plannedPagePath != null && !plannedPagePath.isBlank()) {
                IProject project = project(target.projectName());
                IFile planned = project.getFile(plannedPagePath);
                planned.refreshLocal(IResource.DEPTH_ZERO, new NullProgressMonitor());
                boolean existsOnDisk = planned.getLocation() != null && planned.getLocation().toFile().exists();
                if (planned.exists() || existsOnDisk) {
                    throw new IllegalArgumentException("HTML language page file already exists on disk: " + plannedPagePath);
                }
            }
        }

        public void write(Target target, byte[] bytes) throws Exception {
            // As in BSL method replacement: workspace API preserves exact source and refreshes clean editors.
            target.file().setContents(new ByteArrayInputStream(bytes), false, true, new NullProgressMonitor());
        }

        private record RemovedPage(IFile file, int index) {}

        @Override
        public String addLanguageInModelAndWorkspace(Target target, byte[] bytes) throws Exception {
            IProject project = project(target.projectName());
            IBmModelManager models = ServiceAccess.get(IBmModelManager.class);
            var model = models == null ? null : models.getModel(project);
            if (model == null) throw new IllegalStateException("EDT model is not loaded: " + target.projectName());
            IFile pageFile = model.execute(new AbstractBmTask<IFile>("edt-bridge.htmlTemplate.addLanguage") {
                @Override
                public IFile execute(IBmTransaction transaction, IProgressMonitor monitor) {
                    BasicTemplate template = resolveTemplate(transaction, target.templateFqn());
                    if (template.getTemplateType() != TemplateType.HTML_DOCUMENT
                            || !(template.getTemplate() instanceof HtmlDocument document) || document.eIsProxy()) {
                        throw new IllegalArgumentException("template must be an existing resolved HTML_DOCUMENT");
                    }
                    for (var existing : document.getPages()) {
                        String lang = existing.getLang();
                        if (lang != null && lang.equalsIgnoreCase(target.language())) {
                            throw new IllegalArgumentException("language already exists in HTML template: " + lang
                                    + "; use edt_replace_html_template to update it");
                        }
                    }
                    HtmlDocumentPage created = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage();
                    created.setLang(target.language());
                    document.getPages().add(created);
                    IFile resolvedFile = created.getFile();
                    if (resolvedFile == null || !project.equals(resolvedFile.getProject())) {
                        throw new IllegalStateException("EDT could not resolve a project file for HTML language page: "
                                + target.language());
                    }
                    return resolvedFile;
                }
            });
            return createPageFileWithRollback(pageFile, bytes, () -> model.execute(
                    new AbstractBmTask<Object>("edt-bridge.htmlTemplate.addLanguage.rollback") {
                        @Override
                        public Object execute(IBmTransaction transaction, IProgressMonitor monitor) {
                            BasicTemplate template = resolveTemplate(transaction, target.templateFqn());
                            if (template.getTemplate() instanceof HtmlDocument document && !document.eIsProxy()) {
                                rollbackAddedPage(document, target.language());
                            }
                            return null;
                        }
                    }));
        }

        @Override
        public void removeLanguageInModelAndWorkspace(Target target) throws Exception {
            IProject project = project(target.projectName());
            IBmModelManager models = ServiceAccess.get(IBmModelManager.class);
            var model = models == null ? null : models.getModel(project);
            if (model == null) throw new IllegalStateException("EDT model is not loaded: " + target.projectName());
            RemovedPage removed = model.execute(new AbstractBmTask<RemovedPage>("edt-bridge.htmlTemplate.removeLanguage") {
                @Override
                public RemovedPage execute(IBmTransaction transaction, IProgressMonitor monitor) {
                    BasicTemplate template = resolveTemplate(transaction, target.templateFqn());
                    HtmlDocumentPage selected = selectPage(template, target.language());
                    HtmlDocument document = (HtmlDocument) template.getTemplate();
                    if (document.getPages().size() <= 1) {
                        throw new IllegalArgumentException("cannot remove the last remaining language page of an HTML template: "
                                + target.language());
                    }
                    IFile resolvedFile = selected.getFile();
                    if (resolvedFile == null || !resolvedFile.equals(target.file())) {
                        throw new IllegalArgumentException("HTML language page resource mapping changed; repeat the dry-run");
                    }
                    int index = document.getPages().indexOf(selected);
                    document.getPages().remove(selected);
                    return new RemovedPage(resolvedFile, index);
                }
            });
            deletePageFileWithRollback(removed.file(), target.documentFile(), () -> model.execute(
                    new AbstractBmTask<Object>("edt-bridge.htmlTemplate.removeLanguage.rollback") {
                        @Override
                        public Object execute(IBmTransaction transaction, IProgressMonitor monitor) {
                            BasicTemplate template = resolveTemplate(transaction, target.templateFqn());
                            if (template.getTemplate() instanceof HtmlDocument document && !document.eIsProxy()) {
                                restoreRemovedPage(document, target.language(), removed.index());
                            }
                            return null;
                        }
                    }));
        }

        @Override
        public boolean exportHtmlDocument(Target target) throws Exception {
            IProject project = project(target.projectName());
            IBmModelManager models = ServiceAccess.get(IBmModelManager.class);
            var model = models == null ? null : models.getModel(project);
            if (model == null) throw new IllegalStateException("EDT model is not loaded: " + target.projectName());
            String documentFqn = target.documentFqn();
            if (documentFqn == null || documentFqn.isBlank()) {
                throw new IllegalStateException("HTML document BM FQN is unavailable for export");
            }
            models.waitAllEnqueuedEventsSent();
            IDtProject dtProject = models.getDtProject(model);
            boolean accepted = dtProject != null && models.forceExport(dtProject, documentFqn);
            models.waitAllEnqueuedEventsSent();
            if (!accepted) {
                return false;
            }
            DeleteExportSynchronization.Result sync = DeleteExportSynchronization.await(project, List.of(documentFqn));
            if (target.documentFile() != null) {
                target.documentFile().refreshLocal(IResource.DEPTH_ZERO, new NullProgressMonitor());
            }
            return sync.completed;
        }

        @Override
        public List<String> verifyLanguageRemoved(Target target, List<String> expectedRemainingLanguages) throws Exception {
            IProject project = project(target.projectName());
            IBmModelManager models = ServiceAccess.get(IBmModelManager.class);
            var model = models == null ? null : models.getModel(project);
            if (model == null) throw new IllegalStateException("EDT model is not loaded: " + target.projectName());
            if (target.file() != null) {
                target.file().refreshLocal(IResource.DEPTH_ZERO, new NullProgressMonitor());
                boolean existsOnDisk = target.file().getLocation() != null && target.file().getLocation().toFile().exists();
                if (target.file().exists() || existsOnDisk) {
                    throw new IllegalStateException("deleted HTML language page file still exists: " + target.path());
                }
            }
            if (target.documentFile() == null || !target.documentFile().exists()) {
                throw new IllegalStateException("HTML document file (Template.htmldoc) is missing after export");
            }
            requireFile(target.projectName(), target.documentFile());
            return model.executeReadonlyTask(new AbstractBmTask<List<String>>("edt-bridge.htmlTemplate.verifyRemove") {
                @Override
                public List<String> execute(IBmTransaction transaction, IProgressMonitor monitor) {
                    BasicTemplate template = resolveTemplate(transaction, target.templateFqn());
                    if (template.getTemplateType() != TemplateType.HTML_DOCUMENT
                            || !(template.getTemplate() instanceof HtmlDocument document) || document.eIsProxy()) {
                        throw new IllegalStateException("HTML template is no longer resolved after language removal");
                    }
                    List<String> actual = new ArrayList<>();
                    for (var page : document.getPages()) {
                        if (page.eIsProxy() || page.getLang() == null || page.getLang().isBlank()) {
                            throw new IllegalStateException("HTML template has an unresolved or empty locale after removal");
                        }
                        requireFile(target.projectName(), page.getFile());
                        actual.add(page.getLang());
                    }
                    return actual;
                }
            });
        }

        @Override
        public DcsCheck.Problem unreadableSchema(Target target, String text) {
            IFile file = target.file();
            com._1c.g5.v8.dt.core.platform.IDtProjectManager projects =
                    FormWriteGateway.coreService(com._1c.g5.v8.dt.core.platform.IDtProjectManager.class);
            IResourceLookup lookup = FormWriteGateway.coreService(IResourceLookup.class);
            var dtProject = file == null || projects == null ? null : projects.getDtProject(file.getProject());
            if (dtProject == null || lookup == null) return null;
            // The resource EDT loads a .dcs / .dcss file with, on the text instead of the file: the same reader,
            // the same refusal, the same place in the text.
            var uri = org.eclipse.emf.common.util.URI.createPlatformResourceURI(file.getFullPath().toString(), true);
            org.eclipse.emf.ecore.resource.Resource resource = LIST_SETTINGS.equals(target.language())
                    ? new com._1c.g5.v8.dt.dcs.resource.DcssResource(uri, dtProject, lookup)
                    : new com._1c.g5.v8.dt.dcs.resource.DcsResource(uri, dtProject, lookup);
            String what = LIST_SETTINGS.equals(target.language()) ? "list settings" : "schema";
            try {
                resource.load(new ByteArrayInputStream(text.getBytes(java.nio.charset.StandardCharsets.UTF_8)), Map.of());
                return null;
            } catch (Exception | LinkageError failure) {
                for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
                    if (cause instanceof javax.xml.stream.XMLStreamException stream) {
                        var location = stream.getLocation();
                        int line = location == null ? 0 : Math.max(0, location.getLineNumber());
                        int column = location == null ? 0 : Math.max(0, location.getColumnNumber());
                        if (line == 0) {
                            // EDT's reader puts the place into its message and leaves the location empty.
                            line = DcsCheck.numberAfter(String.valueOf(stream.getMessage()), "Line number = ");
                            column = DcsCheck.numberAfter(String.valueOf(stream.getMessage()), "Column number = ");
                        }
                        return new DcsCheck.Problem("error", "EDT cannot read the " + what + ": " + readerMessage(stream),
                                line, column);
                    }
                    if ("ExportException".equals(cause.getClass().getSimpleName())) {
                        return new DcsCheck.Problem("error", "EDT cannot read the " + what + ": " + cause.getMessage(), 0, 0);
                    }
                }
                // Not a refusal of the reader: the check itself could not run, which says nothing of the text.
                return null;
            } finally {
                resource.unload();
            }
        }

        /** The reader's own words without the location it appends to them. */
        private static String readerMessage(javax.xml.stream.XMLStreamException stream) {
            String message = String.valueOf(stream.getMessage());
            int cut = message.indexOf(", Line number");
            if (cut < 0) cut = message.indexOf('\n');
            return (cut < 0 ? message : message.substring(0, cut)).trim();
        }

        @Override
        public boolean awaitTaken(Target target, long timeoutMs) {
            try {
                IDerivedDataManagerProvider provider = FormWriteGateway.coreService(IDerivedDataManagerProvider.class);
                IProject project = target.metadataFile() != null ? target.metadataFile().getProject()
                        : target.file() != null ? target.file().getProject() : project(target.projectName());
                IDerivedDataManager derived = provider == null ? null : provider.get(project);
                if (derived == null) return false;
                // The workspace delta of the write reaches EDT as the write ends; give its import a moment to queue.
                Thread.sleep(300L);
                return derived.waitAllComputations(timeoutMs) && derived.isAllComputed();
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                return false;
            } catch (RuntimeException | LinkageError failure) {
                return false;
            }
        }

        private static List<IFile> files(Target target) {
            List<IFile> files = new ArrayList<>();
            IProject project = target.metadataFile() != null ? target.metadataFile().getProject()
                    : target.file() != null ? target.file().getProject() : project(target.projectName());
            for (String path : target.pagePaths().values()) files.add(project.getFile(path));
            if (target.metadataFile() != null) files.add(target.metadataFile());
            if (target.documentFile() != null && !files.contains(target.documentFile())) files.add(target.documentFile());
            return files;
        }

        private static void requireBuffersSaved(IFile file, String source) {
            var manager = FileBuffers.getTextFileBufferManager();
            if (manager == null) throw new IllegalStateException("Eclipse text file buffers are unavailable");
            String problem = bufferProblem(manager.getTextFileBuffer(file.getFullPath(), LocationKind.IFILE), source);
            if (problem == null && file.getLocation() != null) {
                problem = bufferProblem(manager.getTextFileBuffer(file.getLocation(), LocationKind.LOCATION), source);
            }
            if (problem != null) throw new IllegalArgumentException(problem + ": " + file.getProjectRelativePath());
        }

        private static boolean matchesFile(IEditorInput input, Target target) {
            IFile file = input instanceof IFileEditorInput fileInput ? fileInput.getFile()
                    : input == null ? null : input.getAdapter(IFile.class);
            return file != null && files(target).contains(file);
        }

        private static void requireEditorSaved(IEditorPart editor, Set<IEditorPart> seen) {
            if (!seen.add(editor)) return;
            if (editor.isDirty()) throw new IllegalArgumentException("save the template editor before replacement");
            if (editor instanceof IDtEditor<?> dt) {
                IEditingContext context = dt.getApiEditingContext();
                if (context == null) throw new IllegalArgumentException("cannot verify the template editor context");
                requireContextSaved(context);
            }
            if (editor instanceof ITextEditor textEditor) {
                var provider = textEditor.getDocumentProvider();
                if (provider == null || provider.mustSaveDocument(editor.getEditorInput())) {
                    throw new IllegalArgumentException("save the template embedded text editor before replacement");
                }
            }
            if (editor instanceof IDtGranularEditorEmbeddedEditorPage<?> page && page.getEmbeddedEditor() != null) {
                requireEditorSaved(page.getEmbeddedEditor(), seen);
            }
            if (editor instanceof MultiPageEditorPart multi && multi.getSelectedPage() instanceof IEditorPart page) {
                requireEditorSaved(page, seen);
            }
        }

        private static IProjectOperationApi operations() {
            IProjectOperationApi operations = ServiceAccess.get(IProjectOperationApi.class);
            if (operations == null) throw new IllegalStateException("exclusive EDT project operations are unavailable");
            return operations;
        }

        private static IProject project(String name) {
            IProject project = ResourcesPlugin.getWorkspace().getRoot().getProject(name);
            if (!project.exists() || !project.isOpen()) throw new IllegalArgumentException("EDT project is missing or closed: " + name);
            return project;
        }

        public void refresh(IFile file) throws Exception {
            // EDT can write the file past the workspace tree; a refresh of the one file makes it visible.
            if (file != null && !file.exists() && file.getLocation() != null && file.getLocation().toFile().isFile()) {
                file.refreshLocal(IResource.DEPTH_ZERO, new NullProgressMonitor());
            }
        }

        private static void requireFile(String projectName, IFile file) {
            if (file == null || !file.exists() || !file.isAccessible()) {
                throw new ContentFileMissingException("existing template file is unavailable in the requested project", file);
            }
            if (!projectName.equals(file.getProject().getName())) {
                throw new IllegalArgumentException("existing template file is unavailable in the requested project");
            }
            if (!file.isSynchronized(IResource.DEPTH_ZERO)) throw new IllegalArgumentException("template file is out of sync; refresh it in EDT");
        }
    }

    private static void onWorkbench(Runnable operation) {
        if (!PlatformUI.isWorkbenchRunning()) { operation.run(); return; }
        Display display = PlatformUI.getWorkbench().getDisplay();
        if (display == null || display.isDisposed()) throw new IllegalStateException("EDT workbench is unavailable");
        if (Display.getCurrent() == display) operation.run(); else dispatchBounded(display::asyncExec, operation, UI_WAIT_MS);
    }

    /**
     * Runs an operation on another thread and waits at most {@code waitMs} for it to start. An operation
     * that has not started by then is abandoned and never runs; one that has started is awaited to the end.
     */
    static void dispatchBounded(Consumer<Runnable> dispatcher, Runnable operation, long waitMs) {
        AtomicInteger state = new AtomicInteger(); // 0 queued, 1 running, 2 abandoned
        CountDownLatch finished = new CountDownLatch(1);
        Throwable[] failure = {null};
        dispatcher.accept(() -> {
            if (!state.compareAndSet(0, 1)) return;
            try { operation.run(); } catch (RuntimeException | Error exception) { failure[0] = exception; }
            finally { finished.countDown(); }
        });
        try {
            if (!finished.await(waitMs, TimeUnit.MILLISECONDS)) {
                if (state.compareAndSet(0, 2)) {
                    throw new BusyException("the EDT UI thread did not respond in " + waitMs + " ms; nothing was written");
                }
                finished.await();
            }
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            if (state.compareAndSet(0, 2)) throw new BusyException("interrupted while waiting for the EDT UI thread");
            throw new IllegalStateException("interrupted while an EDT UI check was running", interrupted);
        }
        if (failure[0] instanceof RuntimeException exception) throw exception;
        if (failure[0] instanceof Error error) throw error;
    }

    /**
     * Starts an EDT project operation that polls its monitor while queued. When the deadline passes before
     * EDT starts it, EDT drops the queued operation and this method reports busy; a started one is not cancelled.
     */
    static void performBounded(BiConsumer<Runnable, IProgressMonitor> perform, Runnable operation, long waitMs) {
        AtomicBoolean started = new AtomicBoolean();
        long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(waitMs);
        IProgressMonitor monitor = new NullProgressMonitor() {
            @Override public boolean isCanceled() {
                return super.isCanceled() || !started.get() && System.nanoTime() - deadline >= 0;
            }
        };
        perform.accept(() -> { started.set(true); operation.run(); }, monitor);
        if (!started.get()) {
            throw new BusyException("another EDT operation holds the project (for example an infobase update "
                    + "waiting for an answer); nothing was written, retry after it completes");
        }
    }

    private static Throwable rootCause(Throwable exception) {
        while (exception.getCause() != null && exception.getCause() != exception) exception = exception.getCause();
        return exception;
    }

    private static String cause(Throwable exception) {
        while (exception.getCause() != null && exception.getCause() != exception) exception = exception.getCause();
        return exception.getClass().getSimpleName() + (exception.getMessage() == null ? "" : ": " + exception.getMessage());
    }
}
