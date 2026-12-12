/*
 * Copyright 2026 edt-bridge contributors.
 * Licensed under the Apache License, Version 2.0.
 */
package io.github.keyfire.edtbridge.edt;

import static org.junit.jupiter.api.Assertions.*;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.dt.core.operations.model.IEditingContext;
import com._1c.g5.v8.dt.htmldocument.model.HtmlDocumentFactory;
import com._1c.g5.v8.dt.metadata.mdclass.MdClassFactory;
import com._1c.g5.v8.dt.metadata.mdclass.TemplateType;
import io.github.keyfire.edtbridge.core.ExactTextReplacement;
import org.junit.jupiter.api.Test;
import org.eclipse.core.filebuffers.ITextFileBuffer;
import org.eclipse.core.resources.IFile;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.runtime.Path;
import org.eclipse.core.runtime.Status;
import org.eclipse.jface.text.Document;
import org.eclipse.ui.IEditorInput;
import org.eclipse.ui.part.FileEditorInput;

class HtmlTemplateRegressionTest {
    @Test void checkedDispatchRethrowsRuntimeFailureConsumedByDispatcher() {
        int[] calls = {0};
        HtmlTemplateGateway.dispatchBounded(Runnable::run, () -> calls[0]++, 1_000);
        assertEquals(1, calls[0]);
        var failure = new IllegalArgumentException("unsaved template editor");
        assertSame(failure, assertThrows(IllegalArgumentException.class, () ->
            HtmlTemplateGateway.dispatchBounded(operation -> {
                try { operation.run(); } catch (RuntimeException ignored) {}
            }, () -> { throw failure; }, 1_000)));
    }

    @Test void checkedDispatchRethrowsErrorConsumedByDispatcher() {
        var failure = new AssertionError("editor dispatch failed");
        assertSame(failure, assertThrows(AssertionError.class, () ->
            HtmlTemplateGateway.dispatchBounded(operation -> {
                try { operation.run(); } catch (Error ignored) {}
            }, () -> { throw failure; }, 1_000)));
    }

    @Test void unresponsiveUiThreadIsReportedBusyAndTheQueuedCheckNeverRuns() {
        Runnable[] queued = {null}; int[] calls = {0};
        assertThrows(HtmlTemplateGateway.BusyException.class,
                () -> HtmlTemplateGateway.dispatchBounded(operation -> queued[0] = operation, () -> calls[0]++, 50));
        queued[0].run();
        assertEquals(0, calls[0]);
    }

    @Test void startedUiCheckIsAwaitedPastTheDeadline() {
        int[] calls = {0};
        HtmlTemplateGateway.dispatchBounded(operation -> new Thread(operation).start(), () -> {
            try { Thread.sleep(200); } catch (InterruptedException ignored) { }
            calls[0]++;
        }, 20);
        assertEquals(1, calls[0]);
    }

    @Test void queuedExclusiveOperationPastTheDeadlineIsDroppedAsBusy() {
        int[] calls = {0};
        // EDT polls the monitor while another operation holds the project and drops the queued one on cancel.
        assertThrows(HtmlTemplateGateway.BusyException.class, () -> HtmlTemplateGateway.performBounded((run, monitor) -> {
            long until = System.nanoTime() + 2_000_000_000L;
            while (!monitor.isCanceled() && System.nanoTime() < until) Thread.onSpinWait();
            if (!monitor.isCanceled()) run.run();
        }, () -> calls[0]++, 30));
        assertEquals(0, calls[0]);
        HtmlTemplateGateway.performBounded((run, monitor) -> { run.run(); assertFalse(monitor.isCanceled()); },
                () -> calls[0]++, 30);
        assertEquals(1, calls[0]);
    }

    @Test void busyRefusalIsFlaggedAndWritesNothing() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.onExclusive = () -> { throw new HtmlTemplateGateway.BusyException("infobase update is waiting for an answer"); };
        var result = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "replacement",
                ExactTextReplacement.hash(access.text), true, true);
        assertFalse(result.ok); assertTrue(result.busy, result.message); assertFalse(result.writeAttempted);
        assertEquals(0, access.writes); assertEquals("old\r\n", access.text);
    }

    @Test void swallowedExclusiveDirtyRefusalCannotReportSuccessOrWrite() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.swallowExclusiveFailure = true;
        access.onSavedCheck = () -> {
            if (access.savedChecks == 2) throw new IllegalArgumentException("unsaved template editor");
        };
        var result = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "replacement",
                ExactTextReplacement.hash(access.text), true, true);
        assertFalse(result.ok, result.message); assertFalse(result.applied); assertFalse(result.verified);
        assertFalse(result.writeAttempted); assertEquals(0, access.writes); assertEquals("old\r\n", access.text);
        assertTrue(result.message.contains("unsaved template editor"), result.message);
    }

    @Test void skippedExclusiveCallbackCannotReportSuccessOrWrite() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.skipExclusiveCallback = true;
        var result = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "replacement",
                ExactTextReplacement.hash(access.text), true, true);
        assertFalse(result.ok, result.message); assertFalse(result.applied); assertFalse(result.verified);
        assertFalse(result.writeAttempted); assertEquals(0, access.writes); assertEquals("old\r\n", access.text);
    }

    @Test void swallowedPostWriteVerificationFailureStillReportsPartialFailure() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.swallowExclusiveFailure = true; access.corruptWrite = true;
        var result = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "replacement",
                ExactTextReplacement.hash(access.text), true, true);
        assertFalse(result.ok, result.message); assertTrue(result.applied); assertFalse(result.verified);
        assertTrue(result.writeAttempted); assertEquals(1, access.writes);
        assertTrue(result.message.contains("written but verification failed"), result.message);
    }

    @Test void fileEditorInputsWithoutFileAdaptersStillMatchOnlyTemplateFiles() throws Exception {
        Map<String, IFile> files = new LinkedHashMap<>();
        IProject project = (IProject) Proxy.newProxyInstance(IProject.class.getClassLoader(),
                new Class<?>[] {IProject.class}, (proxy, method, arguments) -> switch (method.getName()) {
                    case "getFile" -> files.get(arguments[0].toString());
                    case "getName" -> "Demo";
                    default -> null;
                });
        String ru = "src/CommonTemplates/Notice/ru/Template.html";
        String en = "src/CommonTemplates/Notice/en/Template.html";
        String metadata = "src/CommonTemplates/Notice/Notice.mdo";
        String document = "src/CommonTemplates/Notice/Template.htmldocument";
        for (String path : List.of(ru, en, metadata, document)) files.put(path, editorFile(project, path));
        var target = new HtmlTemplateGateway.Target("Demo", "CommonTemplate.Notice", "original-uuid", "HTMLDocument",
                "ru", List.of("ru", "en"), Map.of("ru", ru, "en", en), files.get(ru), files.get(metadata), files.get(document));
        for (String path : List.of(ru, en, metadata, document)) {
            assertTrue(matchesEditorFile(new FileEditorInput(files.get(path)), target),
                    "A native file editor must match its template file without IFile adaptation: " + path);
        }
        assertFalse(matchesEditorFile(new FileEditorInput(editorFile(project,
                "src/CommonTemplates/Other/ru/Template.html")), target));
        assertFalse(matchesEditorFile(null, target));
        IEditorInput adapted = (IEditorInput) Proxy.newProxyInstance(IEditorInput.class.getClassLoader(),
                new Class<?>[] {IEditorInput.class}, (proxy, method, arguments) ->
                    method.getName().equals("getAdapter") && arguments[0] == IFile.class ? files.get(ru) : null);
        assertTrue(matchesEditorFile(adapted, target));
    }

    @Test void resolvesCommonAndIndexedNestedTemplatesAndRefusesNonTemplateObjects() {
        var common = MdClassFactory.eINSTANCE.createCommonTemplate(); common.setName("Notice");
        var owner = MdClassFactory.eINSTANCE.createDataProcessor(); owner.setName("Demo");
        var nested = MdClassFactory.eINSTANCE.createTemplate(); nested.setName("Notice");
        var indexed = MdClassFactory.eINSTANCE.createTemplate(); indexed.setName("Indexed");
        owner.getTemplates().add(nested);
        IBmTransaction transaction = (IBmTransaction) Proxy.newProxyInstance(IBmTransaction.class.getClassLoader(),
                new Class<?>[] {IBmTransaction.class}, (proxy, method, arguments) -> {
                    if (!method.getName().equals("getTopObjectByFqn")) return null;
                    return switch ((String) arguments[0]) {
                        case "CommonTemplate.Notice" -> common;
                        case "DataProcessor.Demo" -> owner;
                        case "DataProcessor.Demo.Template.Notice" -> nested;
                        case "DataProcessor.Demo.Template.Indexed" -> indexed;
                        default -> null;
                    };
                });
        assertSame(common, HtmlTemplateGateway.resolveTemplate(transaction, "CommonTemplate.Notice"));
        assertSame(nested, HtmlTemplateGateway.resolveTemplate(transaction, "DataProcessor.Demo.Template.Notice"));
        assertSame(indexed, HtmlTemplateGateway.resolveTemplate(transaction, "DataProcessor.Demo.Template.Indexed"));
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.resolveTemplate(transaction, "DataProcessor.Demo"));
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.resolveTemplate(transaction, "CommonTemplate.Missing"));
    }

    @Test void dirtyOrStaleBuffersAndApiContextsRefuseEvenWhenSavedBytesAreUnchanged() {
        boolean[] dirty = {false}, synchronizedState = {true}, disposed = {false};
        var document = new Document("<p>Saved</p>\r\n");
        ITextFileBuffer buffer = (ITextFileBuffer) Proxy.newProxyInstance(ITextFileBuffer.class.getClassLoader(),
                new Class<?>[] {ITextFileBuffer.class}, (proxy, method, arguments) -> switch (method.getName()) {
                    case "isDirty" -> dirty[0];
                    case "isSynchronized" -> synchronizedState[0];
                    case "getDocument" -> document;
                    case "getStatus" -> Status.OK_STATUS;
                    default -> null;
                });
        assertNull(HtmlTemplateGateway.bufferProblem(buffer, "<p>Saved</p>\r\n"));
        assertNull(HtmlTemplateGateway.bufferProblem(buffer, "\ufeff<p>Saved</p>\r\n"));
        dirty[0] = true;
        assertNotNull(HtmlTemplateGateway.bufferProblem(buffer, "<p>Saved</p>\r\n"));
        dirty[0] = false; synchronizedState[0] = false;
        assertNotNull(HtmlTemplateGateway.bufferProblem(buffer, "<p>Saved</p>\r\n"));
        synchronizedState[0] = true; document.set("<p>New buffer</p>\r\n");
        assertNotNull(HtmlTemplateGateway.bufferProblem(buffer, "<p>Saved</p>\r\n"));
        IEditingContext context = (IEditingContext) Proxy.newProxyInstance(IEditingContext.class.getClassLoader(),
                new Class<?>[] {IEditingContext.class}, (proxy, method, arguments) -> switch (method.getName()) {
                    case "isDirty" -> dirty[0];
                    case "isDisposed" -> disposed[0];
                    default -> throw new AssertionError("The guard must not save or mutate a context");
                });
        assertDoesNotThrow(() -> HtmlTemplateGateway.requireContextSaved(context));
        dirty[0] = true;
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.requireContextSaved(context));
        dirty[0] = false; disposed[0] = true;
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.requireContextSaved(context));
    }

    @Test void selectsOneExistingLocaleWithoutChangingOtherPagesOrMetadata() {
        var template = MdClassFactory.eINSTANCE.createCommonTemplate();
        template.setName("Notice"); template.setComment("Keep metadata");
        template.setTemplateType(TemplateType.HTML_DOCUMENT);
        var document = HtmlDocumentFactory.eINSTANCE.createHtmlDocument();
        var ru = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage(); ru.setLang("ru");
        var en = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage(); en.setLang("en");
        document.getPages().add(ru); document.getPages().add(en); template.setTemplate(document);
        assertSame(en, HtmlTemplateGateway.selectPage(template, "en"));
        assertEquals(List.of(ru, en), document.getPages());
        assertEquals("Keep metadata", template.getComment());
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.selectPage(template, "de"));
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.selectPage(template, "EN"));
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.selectPage(template, ""));
        var duplicate = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage(); duplicate.setLang("en");
        document.getPages().add(duplicate);
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.selectPage(template, "en"));
        duplicate.setLang("EN");
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.selectPage(template, "ru"));
        template.setTemplateType(TemplateType.TEXT_DOCUMENT);
        assertThrows(IllegalArgumentException.class, () -> HtmlTemplateGateway.selectPage(template, "ru"));
    }

    @Test void previewAndNoOpNeverWriteAndEmptyTextRemainsDistinctFromMissing() {
        var access = new MemoryAccess();
        var gateway = new HtmlTemplateGateway(access);
        var preview = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "", null, false, false);
        assertTrue(preview.ok, preview.message); assertTrue(preview.applyPending);
        assertEquals("old\r\n", preview.oldText); assertEquals("", preview.newText);
        assertEquals("old\r\n", access.text); assertEquals(0, access.writes);
        var missing = gateway.replace("Demo", "CommonTemplate.Notice", "ru", null, null, false, false);
        assertFalse(missing.ok); assertEquals(0, access.writes);
        var noOp = gateway.replace("Demo", "CommonTemplate.Notice", "ru", access.text,
                ExactTextReplacement.hash(access.text), true, true);
        assertTrue(noOp.ok, noOp.message); assertTrue(noOp.unchanged);
        assertEquals(0, access.writes); assertEquals(0, access.exclusiveCalls);
    }

    @Test void applyRequiresCurrentHashAndForceAndRereadsInsideExclusiveOperation() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        assertFalse(gateway.replace("Demo", "CommonTemplate.Notice", "ru", "new", null, true, true).ok);
        assertFalse(gateway.replace("Demo", "CommonTemplate.Notice", "ru", "new",
                ExactTextReplacement.hash(access.text), true, false).ok);
        assertFalse(gateway.replace("Demo", "CommonTemplate.Notice", "ru", "new",
                ExactTextReplacement.hash("stale"), true, true).ok);
        assertEquals(0, access.writes);
        String current = ExactTextReplacement.hash(access.text);
        access.onExclusive = () -> { access.text = "newer user source"; access.stamp++; };
        var result = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "replacement", current, true, true);
        assertFalse(result.ok); assertFalse(result.applied); assertEquals(0, access.writes);
        assertEquals("newer user source", access.text);
    }

    @Test void applyRefusesDirtyEditorAndReboundIdentityEvenWithIdenticalText() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        String hash = ExactTextReplacement.hash(access.text);
        access.dirty = true;
        assertFalse(gateway.replace("Demo", "CommonTemplate.Notice", "ru", "new", hash, true, true).ok);
        assertEquals(0, access.writes);
        access.dirty = false;
        access.onExclusive = () -> access.target = new HtmlTemplateGateway.Target("Demo", "CommonTemplate.Notice",
                "changed-uuid", "HTMLDocument", "ru", List.of("ru", "en"),
                Map.of("ru", "src/CommonTemplates/Notice/ru/Template.html", "en", "src/CommonTemplates/Notice/en/Template.html"),
                null, null, null);
        var rebound = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "new", hash, true, true);
        assertFalse(rebound.ok); assertFalse(rebound.applied); assertEquals(0, access.writes);
    }

    @Test void appliesExactTextVerifiesSavedSourceAndReportsPostWriteFailureAsPartial() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        String replacement = "\ufeff \r\n<p>Привет &amp; bye</p>\n";
        var result = gateway.replace("Demo", "CommonTemplate.Notice", "ru", replacement,
                ExactTextReplacement.hash(access.text), true, true);
        assertTrue(result.ok, result.message); assertTrue(result.applied); assertTrue(result.verified);
        assertEquals(replacement, access.text); assertEquals(1, access.writes);
        assertEquals(List.of("ru", "en"), result.availableLanguages);
        assertEquals("<p>Other language</p>\r\n", access.otherLanguage);
        access.corruptWrite = true;
        var partial = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "next",
                ExactTextReplacement.hash(access.text), true, true);
        assertFalse(partial.ok); assertTrue(partial.applied); assertFalse(partial.verified);
    }

    @Test void changedLocaleMappingAndFileRevisionInvalidateThePreviewWithoutAWrite() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        String hash = ExactTextReplacement.hash(access.text);
        access.onExclusive = () -> access.stamp++;
        var revision = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "new", hash, true, true);
        assertFalse(revision.ok); assertFalse(revision.applied); assertEquals(0, access.writes);
        access.onExclusive = () -> access.target = new HtmlTemplateGateway.Target("Demo", "CommonTemplate.Notice",
                "original-uuid", "HTMLDocument", "ru", List.of("ru", "en"),
                Map.of("ru", "src/CommonTemplates/Notice/en/Template.html", "en", "src/CommonTemplates/Notice/ru/Template.html"),
                null, null, null);
        var mapping = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "new", hash, true, true);
        assertFalse(mapping.ok); assertFalse(mapping.applied); assertEquals(0, access.writes);
    }

    @Test void readReturnsExactSavedSourceAndRefusesDirtySource() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.text = "\ufeff<script>const x = 'a';</script>\r\n";
        var result = gateway.read("Demo", "CommonTemplate.Notice", "ru");
        assertTrue(result.ok, result.message); assertEquals(access.text, result.text);
        assertEquals(ExactTextReplacement.hash(access.text), result.sourceHash);
        access.dirty = true;
        assertFalse(gateway.read("Demo", "CommonTemplate.Notice", "ru").ok);
        assertEquals(0, access.writes);
    }

    @Test void readOnlySourceCanBeReadButCannotProduceAValidReplacementPlan() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.readOnly = true;
        assertTrue(gateway.read("Demo", "CommonTemplate.Notice", "ru").ok);
        var result = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "new", null, false, false);
        assertFalse(result.ok); assertFalse(result.valid); assertEquals(0, access.writes);
    }

    @Test void sourceChangeDuringEditorValidationCannotBeOverwrittenOrReturnedAsCurrent() {
        for (int changeAt : List.of(1, 2)) {
            var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
            String expectedHash = ExactTextReplacement.hash(access.text);
            access.onSavedCheck = () -> {
                if (access.savedChecks == changeAt) { access.text = "newer source during editor validation"; access.stamp++; }
            };
            var result = gateway.replace("Demo", "CommonTemplate.Notice", "ru", "replacement", expectedHash, true, true);
            assertFalse(result.ok); assertFalse(result.applied); assertEquals(0, access.writes);
            assertEquals("newer source during editor validation", access.text);
        }
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.onSavedCheck = () -> { access.text = "new saved source"; access.stamp++; };
        assertFalse(gateway.read("Demo", "CommonTemplate.Notice", "ru").ok);
        assertEquals("new saved source", access.text); assertEquals(0, access.writes);
    }

    @Test void schemaFileWrittenAfterTheTemplateIsAwaitedByTheFirstResolve() {
        HtmlTemplateGateway.noteCreated("Demo", "ExternalReport.Demo.Template.Main");
        var access = new MemoryAccess();
        // EDT answers edt_add_template before its export writes Template.dcs; the model may wrap the refusal.
        access.onResolve = call -> call <= 2 ? new RuntimeException("bm task failed",
                new HtmlTemplateGateway.ContentFileMissingException("existing template file is unavailable in the requested project", null))
                : null;
        var gateway = new HtmlTemplateGateway(access, 5_000);
        var read = gateway.read("Demo", "ExternalReport.Demo.Template.Main", HtmlTemplateGateway.SCHEMA);
        assertTrue(read.ok, read.message);
        assertEquals(2, access.refreshes);
        access.resolves = 0; access.refreshes = 0;
        var preview = gateway.replace("Demo", "ExternalReport.Demo.Template.Main", HtmlTemplateGateway.SCHEMA,
                "<schema/>", null, false, false);
        assertTrue(preview.ok, preview.message);
        assertEquals(2, access.refreshes);
        assertEquals(0, access.writes);
    }

    @Test void htmlReadAwaitsFilesOfANewlyCreatedTemplate() {
        String fqn = "ExternalReport.Demo.Template.NewHtml";
        HtmlTemplateGateway.noteCreated("Demo", fqn);
        var access = new MemoryAccess();
        access.onResolve = call -> call == 1 ? new HtmlTemplateGateway.ContentFileMissingException(
                "existing template file is unavailable in the requested project", null) : null;
        var read = new HtmlTemplateGateway(access, 5_000).read("Demo", fqn, "ru");
        assertTrue(read.ok, read.message);
        assertEquals(1, access.refreshes);
    }

    @Test void schemaFileThatNeverAppearsIsRefusedAfterTheBoundedWait() {
        HtmlTemplateGateway.noteCreated("Demo", "ExternalReport.Demo.Template.Main");
        var access = new MemoryAccess();
        access.onResolve = call -> new HtmlTemplateGateway.ContentFileMissingException(
                "existing template file is unavailable in the requested project", null);
        long started = System.nanoTime();
        var result = new HtmlTemplateGateway(access, 300).replace("Demo", "ExternalReport.Demo.Template.Main",
                HtmlTemplateGateway.SCHEMA, "<schema/>", null, false, false);
        long elapsedMs = (System.nanoTime() - started) / 1_000_000;
        assertFalse(result.ok);
        assertTrue(result.message.contains("unavailable in the requested project"), result.message);
        assertTrue(result.message.contains("ms for EDT to write it"), result.message);
        assertTrue(elapsedMs >= 300 && elapsedMs < 3_000, "waited " + elapsedMs + " ms");
        assertTrue(access.resolves > 1);
        assertEquals(0, access.writes);
    }

    @Test void missingFileOfATemplateNotCreatedJustNowIsRefusedWithoutWaiting() {
        var access = new MemoryAccess();
        access.onResolve = call -> new HtmlTemplateGateway.ContentFileMissingException(
                "existing template file is unavailable in the requested project", null);
        long started = System.nanoTime();
        var result = new HtmlTemplateGateway(access, 60_000).read("Demo", "ExternalReport.Demo.Template.Older",
                HtmlTemplateGateway.SCHEMA);
        assertFalse(result.ok);
        assertEquals(1, access.resolves);
        assertEquals(0, access.refreshes);
        assertTrue((System.nanoTime() - started) / 1_000_000 < 2_000);
        assertFalse(HtmlTemplateGateway.recentlyCreated("Demo", "ExternalReport.Demo.Template.Older"));
        HtmlTemplateGateway.noteCreated("Demo", "ExternalReport.Demo.Template.Older");
        assertTrue(HtmlTemplateGateway.recentlyCreated("Demo", "externalreport.demo.template.older"));
    }

    @Test void missingTemplateAndOtherRefusalsAreReturnedWithoutWaiting() {
        var access = new MemoryAccess();
        access.onResolve = call -> new IllegalArgumentException("existing common or nested template not found: "
                + "ExternalReport.Demo.Template.Missing");
        var gateway = new HtmlTemplateGateway(access, 60_000);
        long started = System.nanoTime();
        var result = gateway.replace("Demo", "ExternalReport.Demo.Template.Missing", HtmlTemplateGateway.SCHEMA,
                "<schema/>", null, false, false);
        assertFalse(result.ok);
        assertTrue(result.message.contains("template not found"), result.message);
        assertEquals(1, access.resolves);
        assertTrue((System.nanoTime() - started) / 1_000_000 < 2_000);
        // A missing page of an older HTML template is also refused immediately.
        access.resolves = 0;
        access.onResolve = call -> new HtmlTemplateGateway.ContentFileMissingException(
                "existing template file is unavailable in the requested project", null);
        assertFalse(gateway.read("Demo", "CommonTemplate.Notice", "ru").ok);
        assertEquals(1, access.resolves);
        assertEquals(0, access.refreshes);
    }

    private static IFile editorFile(IProject project, String path) {
        return (IFile) Proxy.newProxyInstance(IFile.class.getClassLoader(), new Class<?>[] {IFile.class},
                (proxy, method, arguments) -> switch (method.getName()) {
                    case "getProject" -> project;
                    case "getProjectRelativePath" -> new Path(path);
                    case "getFullPath" -> new Path("/Demo/" + path);
                    case "getName" -> new Path(path).lastSegment();
                    case "equals" -> proxy == arguments[0];
                    case "hashCode" -> System.identityHashCode(proxy);
                    case "toString" -> path;
                    default -> null;
                });
    }

    private static boolean matchesEditorFile(IEditorInput input, HtmlTemplateGateway.Target target) throws Exception {
        var access = Class.forName(HtmlTemplateGateway.class.getName() + "$EdtAccess");
        var matches = access.getDeclaredMethod("matchesFile", IEditorInput.class, HtmlTemplateGateway.Target.class);
        matches.setAccessible(true);
        return (Boolean) matches.invoke(null, input, target);
    }

    private static final class MemoryAccess implements HtmlTemplateGateway.Access {
        String text = "old\r\n";
        final String otherLanguage = "<p>Other language</p>\r\n";
        long stamp = 1;
        int writes;
        int exclusiveCalls;
        int savedChecks;
        boolean dirty;
        boolean corruptWrite;
        boolean readOnly;
        boolean swallowExclusiveFailure;
        boolean skipExclusiveCallback;
        int resolves;
        int refreshes;
        Runnable onExclusive = () -> {};
        Runnable onSavedCheck = () -> {};
        /** The failure of the n-th resolve (1-based), or null to resolve. */
        java.util.function.IntFunction<RuntimeException> onResolve = call -> null;
        HtmlTemplateGateway.Target target = new HtmlTemplateGateway.Target("Demo", "CommonTemplate.Notice",
                "original-uuid", "HTMLDocument", "ru", List.of("ru", "en"),
                Map.of("ru", "src/CommonTemplates/Notice/ru/Template.html", "en", "src/CommonTemplates/Notice/en/Template.html"),
                null, null, null);
        public HtmlTemplateGateway.Target resolve(String project, String fqn, String language) {
            RuntimeException failure = onResolve.apply(++resolves);
            if (failure != null) throw failure;
            return target;
        }
        public void refresh(IFile file) { refreshes++; }
        public HtmlTemplateGateway.Source read(HtmlTemplateGateway.Target target) {
            if (target.documentFqn() != null && htmlTexts.containsKey(target.language())) {
                return new HtmlTemplateGateway.Source(htmlTexts.get(target.language()), stamp, "UTF-8");
            }
            return new HtmlTemplateGateway.Source(text, stamp, "UTF-8");
        }
        public void requireSaved(HtmlTemplateGateway.Target target, String source) {
            if (dirty) throw new IllegalArgumentException("unsaved template editor");
            savedChecks++; onSavedCheck.run();
        }
        public void requireWritable(HtmlTemplateGateway.Target target) {
            if (readOnly) throw new IllegalArgumentException("template file is read-only");
        }
        public void exclusive(HtmlTemplateGateway.Target target, Runnable operation) {
            exclusiveCalls++; onExclusive.run();
            if (skipExclusiveCallback) return;
            try { operation.run(); } catch (RuntimeException failure) {
                if (!swallowExclusiveFailure) throw failure;
            }
        }
        byte[] lastWrite;
        public void write(HtmlTemplateGateway.Target target, byte[] bytes) {
            lastWrite = bytes;
            writes++; text = corruptWrite ? "unexpected writer content" : ExactTextReplacement.decode(bytes); stamp++;
        }
        /** What EDT's own reader says about a schema text; null reads it. */
        io.github.keyfire.edtbridge.core.DcsCheck.Problem unreadable;
        int takeWaits;
        boolean documentReadOnly;
        boolean exportSucceeds = true;
        int removals;
        int additions;
        int exports;
        boolean pageFileAlreadyExists;
        String documentPath = "src/CommonTemplates/Notice/Template.htmldoc";
        List<String> htmlProjectLanguages = new java.util.ArrayList<>(List.of("ru", "en"));
        List<String> htmlLanguages = new java.util.ArrayList<>(List.of("ru", "en"));
        Map<String, String> htmlTexts = new LinkedHashMap<>(Map.of(
                "ru", "<p>Русский</p>\r\n",
                "en", "<p>English</p>\r\n"));
        List<String> verifiedRemainingOverride;
        boolean useCustomTargetForHtml;
        public HtmlTemplateGateway.Target resolveHtml(String project, String fqn, String language) {
            RuntimeException failure = onResolve.apply(++resolves);
            if (failure != null) throw failure;
            if (useCustomTargetForHtml) return target;
            Map<String, String> paths = new LinkedHashMap<>();
            for (String lang : htmlLanguages) {
                paths.put(lang, "src/CommonTemplates/Notice/" + lang + ".html");
            }
            return new HtmlTemplateGateway.Target(project, fqn, "original-uuid", "HTMLDocument",
                    language, htmlLanguages, paths, null, null, null, documentPath, fqn + ".Template",
                    htmlProjectLanguages);
        }
        public void requireWritableForRemove(HtmlTemplateGateway.Target target) {
            requireWritable(target);
            if (documentReadOnly) throw new IllegalArgumentException("HTML document file (Template.htmldoc) is read-only");
        }
        public void requireWritableForAdd(HtmlTemplateGateway.Target target, String plannedPagePath) {
            if (documentReadOnly) throw new IllegalArgumentException("HTML document file (Template.htmldoc) is read-only");
            if (pageFileAlreadyExists) {
                throw new IllegalArgumentException("HTML language page file already exists on disk: " + plannedPagePath);
            }
        }
        public String addLanguageInModelAndWorkspace(HtmlTemplateGateway.Target target, byte[] bytes) {
            additions++;
            htmlLanguages.add(target.language());
            htmlTexts.put(target.language(), corruptWrite ? "unexpected writer content" : ExactTextReplacement.decode(bytes));
            return "src/CommonTemplates/Notice/" + target.language() + ".html";
        }
        public void removeLanguageInModelAndWorkspace(HtmlTemplateGateway.Target target) {
            removals++;
            htmlLanguages.remove(target.language());
            htmlTexts.remove(target.language());
        }
        public boolean exportHtmlDocument(HtmlTemplateGateway.Target target) {
            exports++;
            return exportSucceeds;
        }
        public List<String> verifyLanguageRemoved(HtmlTemplateGateway.Target target, List<String> expected) {
            return verifiedRemainingOverride != null ? verifiedRemainingOverride : List.copyOf(htmlLanguages);
        }
        public io.github.keyfire.edtbridge.core.DcsCheck.Problem unreadableSchema(HtmlTemplateGateway.Target target, String text) {
            return unreadable;
        }
        public boolean awaitTaken(HtmlTemplateGateway.Target target, long timeoutMs) { takeWaits++; return true; }
    }

    // EDT-DCS-03: a schema is checked before it is written, and EDT is given the time to take it.
    private static final String SCHEMA_HEAD = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
            + "<DataCompositionSchema xmlns=\"http://v8.1c.ru/8.1/data-composition-system/schema\" "
            + "xmlns:dcsset=\"http://v8.1c.ru/8.1/data-composition-system/settings\" "
            + "xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\">\n";
    private static final String NO_SOURCE = SCHEMA_HEAD
            + "\t<dataSource>\n\t\t<name>Source</name>\n\t\t<dataSourceType>Local</dataSourceType>\n\t</dataSource>\n"
            + "\t<dataSet xsi:type=\"DataSetQuery\">\n\t\t<name>Orders</name>\n\t\t<query>SELECT 1</query>\n\t</dataSet>\n"
            + "</DataCompositionSchema>\n";
    private static final String READABLE = NO_SOURCE.replace("\t\t<query>", "\t\t<dataSource>Source</dataSource>\n\t\t<query>");

    @Test void aDryRunOfASchemaWithoutADataSourceSaysSoAndIsNotValid() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        var preview = gateway.replace("Demo", "ExternalReport.Demo.Template.Main", HtmlTemplateGateway.SCHEMA,
                NO_SOURCE, null, false, false);
        assertTrue(preview.ok, preview.message);
        assertFalse(preview.valid);
        assertTrue(preview.problems.get(0).message().startsWith("data set Orders has no dataSource"), preview.problems.toString());
        assertTrue(preview.message.contains("has no dataSource"), preview.message);
    }

    @Test void aSchemaEdtCannotReadIsNotWrittenAndTheRefusalNamesThePlace() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.unreadable = new io.github.keyfire.edtbridge.core.DcsCheck.Problem("error",
                "EDT cannot read the schema: Wrong element: {schema}unknownElement", 14, 19);
        var write = gateway.replace("Demo", "ExternalReport.Demo.Template.Main", HtmlTemplateGateway.SCHEMA,
                READABLE, ExactTextReplacement.hash("old\r\n"), true, true);
        assertFalse(write.ok);
        assertEquals(0, access.writes);
        assertTrue(write.message.contains("would keep the previous one"), write.message);
        assertTrue(write.message.contains("(line 14, column 19)"), write.message);
    }

    @Test void xdtoRefusalStillPreventsWritingASchemaWithASemanticError() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.unreadable = new io.github.keyfire.edtbridge.core.DcsCheck.Problem("error",
                "EDT cannot read the schema: Wrong element: {schema}unknownElement", 14, 19);
        String rejected = NO_SOURCE.replace("</DataCompositionSchema>", "\t<unknownElement/>\n</DataCompositionSchema>");
        var preview = gateway.replaceSchema("Demo", "ExternalReport.Demo.Template.Main", rejected, null, false, false);
        assertTrue(preview.ok, preview.message);
        assertFalse(preview.valid);
        assertEquals(2, preview.problems.size(), preview.problems.toString());
        assertTrue(preview.problems.get(0).message().contains("Wrong element"), preview.problems.toString());
        assertTrue(preview.problems.get(1).message().contains("has no dataSource"), preview.problems.toString());

        var write = gateway.replaceSchema("Demo", "ExternalReport.Demo.Template.Main", rejected,
                preview.sourceHash, true, true);
        assertFalse(write.ok, write.message);
        assertFalse(write.writeAttempted);
        assertTrue(write.message.contains("(line 14, column 19)"), write.message);
        assertEquals(0, access.writes);
        assertEquals("old\r\n", access.text);
    }

    @Test void malformedXmlAndWrongRootsAreRejectedBeforeTheXDtoReader() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.unreadable = new io.github.keyfire.edtbridge.core.DcsCheck.Problem("error",
                "EDT cannot read the schema: the reader should not have been called", 14, 19);
        for (String rejected : List.of(READABLE.replace("</dataSet>", "</other>"), "<Schema/>")) {
            var result = gateway.replaceSchema("Demo", "ExternalReport.Demo.Template.Main", rejected,
                    ExactTextReplacement.hash(access.text), true, true);
            assertFalse(result.ok, result.message);
            assertEquals(1, result.problems.size(), result.problems.toString());
            assertFalse(result.problems.contains(access.unreadable), result.problems.toString());
        }
        assertEquals(0, access.writes);
    }

    @Test void aSchemaWithABomKeepsItsExactSourceAndHashThroughReadAndReplace() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        String fqn = "ExternalReport.Demo.Template.Main";
        String original = "\uFEFF" + READABLE.replace("\n", "\r\n");
        access.text = original;
        var read = gateway.readSchema("Demo", fqn);
        assertTrue(read.ok, read.message);
        assertEquals(original, read.text);
        assertEquals(ExactTextReplacement.hash(original), read.sourceHash);
        assertNotEquals(ExactTextReplacement.hash(original.substring(1)), read.sourceHash);

        String updated = original.replace("SELECT 1", "SELECT 2");
        var preview = gateway.replaceSchema("Demo", fqn, updated, read.sourceHash, false, false);
        assertTrue(preview.valid, preview.message);
        assertEquals(updated, preview.newText);
        assertEquals(read.sourceHash, preview.sourceHash);
        assertEquals(0, access.writes);

        var write = gateway.replaceSchema("Demo", fqn, updated, preview.sourceHash, true, true);
        assertTrue(write.ok, write.message);
        assertTrue(write.verified);
        assertArrayEquals(updated.getBytes(StandardCharsets.UTF_8), access.lastWrite);
        var reread = gateway.readSchema("Demo", fqn);
        assertEquals(updated, reread.text);
        assertEquals(preview.resultHash, reread.sourceHash);
    }

    @Test void aWrittenSchemaWaitsUntilEdtHasTakenIt() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        var write = gateway.replace("Demo", "ExternalReport.Demo.Template.Main", HtmlTemplateGateway.SCHEMA,
                READABLE, ExactTextReplacement.hash("old\r\n"), true, true);
        assertTrue(write.ok, write.message);
        assertEquals(1, access.writes);
        assertEquals(1, access.takeWaits);
        assertEquals(Boolean.TRUE, write.revalidated);
        assertTrue(write.valid);
    }

    @Test void removeLanguageDryRunAndApplyRemoveOnlyTargetLanguageAndPreserveOthers() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        String ruOriginal = access.htmlTexts.get("ru");
        String ruOriginalHash = ExactTextReplacement.hash(ruOriginal);
        String enOriginalHash = ExactTextReplacement.hash(access.htmlTexts.get("en"));

        var preview = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "en", null, false, false);
        assertTrue(preview.ok, preview.message);
        assertTrue(preview.found);
        assertTrue(preview.valid);
        assertTrue(preview.applyPending);
        assertFalse(preview.applied);
        assertEquals(List.of("ru", "en"), preview.availableLanguages);
        assertEquals("en", preview.language);
        assertEquals(List.of("ru"), preview.remainingLanguages);
        assertEquals("src/CommonTemplates/Notice/en.html", preview.path);
        assertEquals("src/CommonTemplates/Notice/Template.htmldoc", preview.documentPath);
        assertEquals(enOriginalHash, preview.sourceHash);
        assertEquals(2, preview.changes.size());
        assertEquals(0, access.removals);
        assertEquals(0, access.exports);
        assertEquals(List.of("ru", "en"), access.htmlLanguages);

        // apply=true without force=true is refused without changing model or disk.
        var noForce = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "en", null, true, false);
        assertFalse(noForce.ok);
        assertFalse(noForce.applied);
        assertFalse(noForce.writeAttempted);
        assertTrue(noForce.message.contains("force=true"), noForce.message);
        assertEquals(0, access.removals);

        // apply=true with force=true removes only en and keeps ru byte-identical.
        var applied = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "en", enOriginalHash, true, true);
        assertTrue(applied.ok, applied.message);
        assertTrue(applied.applied);
        assertTrue(applied.verified);
        assertEquals(Boolean.TRUE, applied.exported);
        assertEquals(Boolean.TRUE, applied.revalidated);
        assertEquals(List.of("ru", "en"), applied.availableLanguages);
        assertEquals(List.of("ru"), applied.remainingLanguages);
        assertEquals(1, access.removals);
        assertEquals(1, access.exports);
        assertEquals(List.of("ru"), access.htmlLanguages);
        assertEquals(ruOriginalHash, ExactTextReplacement.hash(access.htmlTexts.get("ru")));
    }

    @Test void removeLanguageRefusesLastLanguageUnknownLanguageDirtyEditorReadOnlyAndStaleHash() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);

        // Unknown language reports availableLanguages.
        var unknown = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "de", null, false, false);
        assertFalse(unknown.ok);
        assertTrue(unknown.found);
        assertEquals(List.of("ru", "en"), unknown.availableLanguages);
        assertTrue(unknown.message.contains("language not found: de"), unknown.message);
        assertTrue(unknown.message.contains("[ru, en]"), unknown.message);
        assertEquals(0, access.removals);

        // Dirty editor refuses both preview and apply.
        access.dirty = true;
        var dirty = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "en", null, true, true);
        assertFalse(dirty.ok);
        assertFalse(dirty.writeAttempted);
        assertTrue(dirty.message.contains("unsaved template editor"), dirty.message);
        access.dirty = false;

        // Read-only Template.htmldoc refuses removal.
        access.documentReadOnly = true;
        var readOnlyDoc = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "en", null, true, true);
        assertFalse(readOnlyDoc.ok);
        assertFalse(readOnlyDoc.writeAttempted);
        assertTrue(readOnlyDoc.message.contains("read-only"), readOnlyDoc.message);
        access.documentReadOnly = false;

        // Stale expectedHash refuses removal.
        var stale = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "en",
                ExactTextReplacement.hash("different"), true, true);
        assertFalse(stale.ok);
        assertFalse(stale.writeAttempted);
        assertTrue(stale.message.contains("expectedHash"), stale.message);

        // Last remaining language page is refused.
        access.htmlLanguages = new java.util.ArrayList<>(List.of("ru"));
        var last = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "ru", null, true, true);
        assertFalse(last.ok);
        assertTrue(last.found);
        assertFalse(last.writeAttempted);
        assertEquals(List.of("ru"), last.availableLanguages);
        assertTrue(last.message.contains("last remaining language page"), last.message);
        assertEquals(0, access.removals);
    }

    @Test void removeLanguageFlagsBusyAndReportsExportOrVerificationFailureAsPartial() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.onExclusive = () -> { throw new HtmlTemplateGateway.BusyException("project busy"); };
        var busy = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "en", null, true, true);
        assertFalse(busy.ok);
        assertTrue(busy.busy, busy.message);
        assertFalse(busy.writeAttempted);
        assertEquals(0, access.removals);

        access.onExclusive = () -> {};
        access.exportSucceeds = false;
        var exportFailed = gateway.removeLanguage("Demo", "CommonTemplate.Notice", "en", null, true, true);
        assertFalse(exportFailed.ok);
        assertTrue(exportFailed.applied);
        assertFalse(exportFailed.verified);
        assertEquals(Boolean.FALSE, exportFailed.exported);
        assertTrue(exportFailed.message.contains("export or verification failed"), exportFailed.message);
    }

    @Test void addLanguageDryRunAndApplyCreatePagePreservingExistingLanguages() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.htmlLanguages = new java.util.ArrayList<>(List.of("ru"));
        access.htmlTexts = new LinkedHashMap<>(Map.of("ru", "<p>Русский</p>\r\n"));
        String ruOriginalHash = ExactTextReplacement.hash(access.htmlTexts.get("ru"));
        String enText = "\ufeff<html><body><p>Hello</p></body></html>\r\n";
        String expectedEnHash = ExactTextReplacement.hash(enText);

        var preview = gateway.addLanguage("Demo", "CommonTemplate.Notice", "en", enText, false);
        assertTrue(preview.ok, preview.message);
        assertTrue(preview.found);
        assertTrue(preview.valid);
        assertTrue(preview.applyPending);
        assertFalse(preview.applied);
        assertEquals(List.of("ru"), preview.availableLanguages);
        assertEquals(List.of("ru", "en"), preview.projectLanguages);
        assertEquals(List.of("ru", "en"), preview.resultingLanguages);
        assertEquals("en", preview.language);
        assertEquals("src/CommonTemplates/Notice/en.html", preview.path);
        assertEquals("src/CommonTemplates/Notice/Template.htmldoc", preview.documentPath);
        assertEquals(expectedEnHash, preview.resultHash);
        assertEquals(2, preview.changes.size());
        assertEquals(0, access.additions);
        assertEquals(0, access.exports);

        var applied = gateway.addLanguage("Demo", "CommonTemplate.Notice", "en", enText, true);
        assertTrue(applied.ok, applied.message);
        assertTrue(applied.applied);
        assertTrue(applied.verified);
        assertEquals(Boolean.TRUE, applied.exported);
        assertEquals(Boolean.TRUE, applied.revalidated);
        assertEquals(List.of("ru", "en"), applied.availableLanguages);
        assertEquals(List.of("ru", "en"), applied.resultingLanguages);
        assertEquals(expectedEnHash, applied.sourceHash);
        assertEquals(expectedEnHash, applied.resultHash);
        assertEquals(1, access.additions);
        assertEquals(1, access.exports);
        assertEquals(enText, access.htmlTexts.get("en"));
        assertEquals(ruOriginalHash, ExactTextReplacement.hash(access.htmlTexts.get("ru")));
    }

    @Test void addLanguageDefaultsTextToEmptyAndRefusesDuplicateUnconfiguredDirtyAndExistingFile() {
        var access = new MemoryAccess(); var gateway = new HtmlTemplateGateway(access);
        access.htmlLanguages = new java.util.ArrayList<>(List.of("ru"));
        access.htmlTexts = new LinkedHashMap<>(Map.of("ru", "<p>Русский</p>\r\n"));

        // Duplicate language suggests edt_replace_html_template.
        var duplicate = gateway.addLanguage("Demo", "CommonTemplate.Notice", "ru", "<p>New</p>", false);
        assertFalse(duplicate.ok);
        assertTrue(duplicate.found);
        assertTrue(duplicate.message.contains("already exists"), duplicate.message);
        assertTrue(duplicate.message.contains("edt_replace_html_template"), duplicate.message);

        // Language not configured in project is refused.
        var unconfigured = gateway.addLanguage("Demo", "CommonTemplate.Notice", "de", "<p>Hallo</p>", true);
        assertFalse(unconfigured.ok);
        assertFalse(unconfigured.writeAttempted);
        assertTrue(unconfigured.message.contains("not configured"), unconfigured.message);

        // Dirty editor refuses addition.
        access.dirty = true;
        var dirty = gateway.addLanguage("Demo", "CommonTemplate.Notice", "en", "<p>Hello</p>", true);
        assertFalse(dirty.ok);
        assertFalse(dirty.writeAttempted);
        assertTrue(dirty.message.contains("unsaved template editor"), dirty.message);
        access.dirty = false;

        // Pre-existing orphaned file on disk refuses addition.
        access.pageFileAlreadyExists = true;
        var existingFile = gateway.addLanguage("Demo", "CommonTemplate.Notice", "en", "<p>Hello</p>", true);
        assertFalse(existingFile.ok);
        assertFalse(existingFile.writeAttempted);
        assertTrue(existingFile.message.contains("already exists on disk"), existingFile.message);
        access.pageFileAlreadyExists = false;

        // Omitted text creates an empty page with exact SHA-256 of empty string.
        var emptyAdded = gateway.addLanguage("Demo", "CommonTemplate.Notice", "en", null, true);
        assertTrue(emptyAdded.ok, emptyAdded.message);
        assertEquals(ExactTextReplacement.hash(""), emptyAdded.sourceHash);
        assertEquals("", access.htmlTexts.get("en"));
    }

    @Test void addAndRemoveFileFailuresCompensateModelAndCleanupCreatedFile() {
        var document = HtmlDocumentFactory.eINSTANCE.createHtmlDocument();
        var ru = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage(); ru.setLang("ru");
        var en = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage(); en.setLang("en");
        document.getPages().add(ru);
        document.getPages().add(en);

        // 1. Add rollback when file already exists on disk: model page removed, existing file NOT deleted.
        int[] deletes = {0};
        boolean[] exists = {true};
        boolean[] failSetCharset = {false};
        IFile file = (IFile) Proxy.newProxyInstance(IFile.class.getClassLoader(), new Class<?>[] {IFile.class},
                (proxy, method, arguments) -> switch (method.getName()) {
                    case "getProjectRelativePath" -> new Path("src/CommonTemplates/Notice/en.html");
                    case "exists" -> exists[0];
                    case "create" -> { exists[0] = true; yield null; }
                    case "getCharset" -> "Cp1251";
                    case "setCharset" -> {
                        if (failSetCharset[0]) throw new IllegalStateException("charset write failed");
                        yield null;
                    }
                    case "delete" -> { deletes[0]++; exists[0] = false; yield null; }
                    default -> null;
                });
        assertThrows(IllegalStateException.class, () -> HtmlTemplateGateway.createPageFileWithRollback(
                file, "<p>en</p>".getBytes(StandardCharsets.UTF_8),
                () -> HtmlTemplateGateway.rollbackAddedPage(document, "en")));
        assertEquals(List.of("ru"), document.getPages().stream().map(p -> p.getLang()).toList());
        assertEquals(0, deletes[0]);

        // 2. Add rollback when setCharset fails after file.create: both created file and model page are rolled back.
        var enAgain = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage(); enAgain.setLang("en");
        document.getPages().add(enAgain);
        exists[0] = false;
        failSetCharset[0] = true;
        assertThrows(IllegalStateException.class, () -> HtmlTemplateGateway.createPageFileWithRollback(
                file, "<p>en</p>".getBytes(StandardCharsets.UTF_8),
                () -> HtmlTemplateGateway.rollbackAddedPage(document, "en")));
        assertEquals(List.of("ru"), document.getPages().stream().map(p -> p.getLang()).toList());
        assertEquals(1, deletes[0]);

        // 3. Remove rollback when pageFile.delete fails: page is restored at its original index.
        var de = HtmlDocumentFactory.eINSTANCE.createHtmlDocumentPage(); de.setLang("de");
        document.getPages().add(0, de); // [de, ru]
        int removedIndex = document.getPages().indexOf(de);
        document.getPages().remove(de); // [ru]
        IFile lockedFile = (IFile) Proxy.newProxyInstance(IFile.class.getClassLoader(), new Class<?>[] {IFile.class},
                (proxy, method, arguments) -> {
                    if ("delete".equals(method.getName())) throw new IllegalStateException("file is locked");
                    return null;
                });
        assertThrows(IllegalStateException.class, () -> HtmlTemplateGateway.deletePageFileWithRollback(
                lockedFile, null, () -> HtmlTemplateGateway.restoreRemovedPage(document, "de", removedIndex)));
        assertEquals(List.of("de", "ru"), document.getPages().stream().map(p -> p.getLang()).toList());
    }
}
