/*
 * edt-bridge - a 1C:EDT bridge that exposes the live EDT model over MCP.
 * Copyright 2026 edt-bridge contributors.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package io.github.keyfire.edtbridge.edt;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;

import io.github.keyfire.edtbridge.core.Jobs;
import io.github.keyfire.edtbridge.core.MarkerFreshness;
import io.github.keyfire.edtbridge.core.MetadataPaths;
import io.github.keyfire.edtbridge.core.ModelReadinessWait;
import io.github.keyfire.edtbridge.core.ProblemFilter;
import io.github.keyfire.edtbridge.core.UnreadableFiles;
import io.github.keyfire.edtbridge.core.ServiceWait;
import io.github.keyfire.edtbridge.core.ValidationSettle;
import org.eclipse.core.resources.IContainer;
import org.eclipse.core.resources.IFile;
import org.eclipse.core.resources.IProject;
import org.eclipse.core.resources.IMarker;
import org.eclipse.core.resources.IResource;
import org.eclipse.core.resources.IWorkspaceRoot;
import org.eclipse.core.resources.IncrementalProjectBuilder;
import org.eclipse.core.resources.ResourcesPlugin;
import org.eclipse.core.runtime.CoreException;
import org.eclipse.core.runtime.IPath;
import org.eclipse.core.runtime.IProgressMonitor;
import org.eclipse.core.runtime.NullProgressMonitor;
import org.eclipse.core.runtime.jobs.Job;
import org.eclipse.core.runtime.jobs.IJobManager;
import org.eclipse.core.runtime.IStatus;
import org.eclipse.core.runtime.OperationCanceledException;
import com._1c.g5.v8.bm.core.IBmObject;
import com._1c.g5.v8.bm.core.IBmTransaction;
import com._1c.g5.v8.bm.integration.AbstractBmTask;
import com._1c.g5.v8.bm.integration.IBmModel;
import com._1c.g5.v8.derived.IDerivedDataManager;
import com.e1c.g5.v8.dt.check.ICheckScheduler;
import com.e1c.g5.v8.dt.check.settings.ICheckRepository;
import org.eclipse.emf.common.util.URI;
import org.eclipse.emf.ecore.EObject;
import com._1c.g5.v8.dt.validation.marker.IMarkerManager;
import com._1c.g5.v8.dt.validation.marker.Marker;
import com._1c.g5.v8.dt.validation.marker.MarkerFilter;
import com._1c.g5.v8.dt.validation.marker.MarkerSeverity;
import com._1c.g5.v8.dt.validation.marker.PlainEObjectMarker;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import com._1c.g5.v8.dt.core.lifecycle.IDtProjectResourceLifecycleBootstrap;
import com._1c.g5.v8.dt.core.lifecycle.ProjectRestartJob;
import com._1c.g5.v8.dt.core.lifecycle.ServiceLifecycleJob;
import com._1c.g5.v8.dt.core.platform.IDtProjectManager;
import com._1c.g5.v8.dt.core.platform.IDerivedDataManagerProvider;
import com._1c.g5.v8.dt.core.platform.IResourceLookup;
import com._1c.g5.v8.dt.core.platform.IWorkspaceOrchestrator;
import com._1c.g5.wiring.ServiceAccess;

/**
 * Project-level reads: validation problems (Eclipse + EDT check markers) and the workspace project
 * list. Split out of the original model gateway to keep that file focused; behaviour is unchanged.
 */
public final class ProjectGateway {

    /** A single validation problem (errors and warnings). */
    public static final class Problem {
        public String project;
        public String severity; // ERROR | WARNING | INFO
        public String message;
        public String resource; // project-relative path
        public int line;        // -1 if not applicable
        public String markerType;
        public String source;   // "eclipse" (Eclipse IMarker) | "edt-check" (EDT check store)
        public String checkId;  // EDT check id, e.g. com.e1c.v8codestyle.bsl:module-unused-local-variable
        public String sourceType;  // which validation produced it - tells a standards check from EDT's own
        public java.util.Map<String, String> extraInfo; // whatever the check attached, e.g. its own uid
        public String edtSeverity; // EDT grade for edt-check: BLOCKER/CRITICAL/MAJOR/MINOR/TRIVIAL
        public String location; // EDT location, e.g. "строка 8" or a field presentation
        /** The marker predates the last change of its file on disk - see MarkerFreshness. */
        public boolean stale;
        /** The file changed on disk and the workspace has not read the change yet. */
        public boolean unsynchronized;
        /** The marker predates the last change of its file, and EDT checked the file since without renewing it. */
        public boolean leftover;
        /** When the marker was created, epoch ms; 0 when the marker does not say. */
        public long markerCreatedAt;
        /** The last write of the file on disk, epoch ms; 0 when the file was not found. */
        public long fileModifiedAt;
        /** Project-relative path of the file behind an EDT check marker, once traced; else null. */
        public String filePath;
        /** The workspace resource the problem sits on, when known - what the freshness check reads. */
        IResource file;
        /** The EDT check marker behind an edt-check problem, kept to trace its file on demand. */
        Marker edtMarker;
    }

    /** The projects a validation call addresses: the named one when open, else every open project. */
    private static List<IProject> selectProjects(String projectName) {
        IWorkspaceRoot root = ResourcesPlugin.getWorkspace().getRoot();
        List<IProject> projects = new ArrayList<>();
        if (projectName != null && !projectName.isBlank()) {
            IProject p = root.getProject(projectName);
            if (p.exists() && p.isOpen()) {
                projects.add(p);
            }
        } else {
            for (IProject p : root.getProjects()) {
                if (p.isOpen()) {
                    projects.add(p);
                }
            }
        }
        return projects;
    }

    public List<Problem> getProjectErrors(String projectName) throws CoreException {
        List<IProject> projects = selectProjects(projectName);

        List<Problem> out = new ArrayList<>();
        for (IProject p : projects) {
            // 1) Standard Eclipse markers (syntax/build problems surfaced as IMarker.PROBLEM).
            IMarker[] markers = p.findMarkers(IMarker.PROBLEM, true, IResource.DEPTH_INFINITE);
            for (IMarker m : markers) {
                int sev = m.getAttribute(IMarker.SEVERITY, IMarker.SEVERITY_INFO);
                if (sev != IMarker.SEVERITY_ERROR && sev != IMarker.SEVERITY_WARNING) {
                    continue;
                }
                Problem pr = new Problem();
                pr.project = p.getName();
                pr.severity = (sev == IMarker.SEVERITY_ERROR) ? "ERROR" : "WARNING";
                pr.message = m.getAttribute(IMarker.MESSAGE, "");
                IResource r = m.getResource();
                pr.resource = (r.getProjectRelativePath() != null)
                        ? r.getProjectRelativePath().toString()
                        : r.getName();
                pr.line = m.getAttribute(IMarker.LINE_NUMBER, -1);
                try {
                    pr.markerCreatedAt = m.getCreationTime();
                } catch (CoreException e) {
                    pr.markerCreatedAt = 0;
                }
                pr.file = r;
                try {
                    pr.markerType = m.getType();
                } catch (CoreException e) {
                    pr.markerType = "?";
                }
                pr.source = "eclipse";
                out.add(pr);
            }
            // 2) EDT validation markers (the "Standards"/check results, com.e1c.v8codestyle & co).
            //    These live in EDT's OWN marker store (IMarkerManager), NOT as Eclipse IMarker, so
            //    step 1 misses them – yet this is exactly what EDT's Problems/Checks view shows.
            out.addAll(readEdtCheckMarkers(p));
        }
        return out;
    }

    /** A filtered, counted view of the validation problems: the answer to "what is wrong with the
     *  module/object I just edited", without serialising the other thousands. */
    public static final class ProblemReport {
        public String project;          // echo of projectName (null = all open projects)
        public int total;               // problems matching the filters
        public int totalBeforeFilter;   // all problems collected (baseline for a before/after compare)
        public int errors;
        public int warnings;
        public int infos;
        public int scopeErrors;         // all ERRORs in location scope (before severity filter)
        public int scopeWarnings;       // all WARNINGs in location scope (before severity filter)
        public int scopeInfos;          // all INFOs in location scope (before severity filter)
        public int eclipse;             // by source: standard Eclipse markers
        public int edtCheck;            // by source: EDT check markers
        public boolean countOnly;
        public boolean truncated;       // the returned list was capped at limit
        public int limit;
        public List<Problem> problems = new ArrayList<>();
        // Disk folder behind each validated project. The model validates the REGISTERED
        // folder, and a caller editing a parallel checkout of the same sources gets a
        // plausible-looking report about the WRONG tree - silently, since the file names
        // match. Naming the folders lets the caller see the divergence.
        public java.util.Map<String, String> locations = new java.util.LinkedHashMap<>();
        /** Listed problems whose marker predates the last change of their file; -1 when nothing
         *  was listed to judge (countOnly). */
        public int staleCount = -1;
        /** Listed problems left over from an earlier version of their file; they keep the report complete. */
        public int leftoverCount;
        /** Whether freshness was inspected for every filtered marker before presentation limits. */
        public boolean markerFreshnessComplete;
        /** Files in scope the workspace has not read since their last write on disk - the first
         *  few; unsynchronizedCount says how many there are. */
        public List<String> unsynchronized = new ArrayList<>();
        public int unsynchronizedCount;
        /** What to do about the stale and unsynchronized findings; null when there are none. */
        public String hint;
        /** The refresh that preceded this report, when the caller asked for one. */
        public RefreshResult refreshed;
        /** The readiness wait that preceded a non-refresh read when waitSeconds > 0. */
        public ModelReadinessWait.Result readinessWait;
        public boolean modelReady;
        public java.util.List<ProjInfo> modelStatus = new ArrayList<>();
        public int unresolvedEdtMarkers;
        public java.util.Map<String, Object> diagnostics;
    }

    /**
     * Filtered problems for a project. Additive over {@link #getProjectErrors}: narrow to one object
     * ({@code fqn}) or module ({@code modulePath}), to one or SEVERAL severities
     * ({@code severity}: "ERROR", "ERROR,WARNING", ...), and/or
     * ask for {@code countOnly} (the counts, no list). The location filter matches a problem's
     * project-relative resource path, so it targets the Eclipse syntax/build markers precisely; an EDT
     * check marker is addressed by object presentation, so an {@code fqn} filter also matches by name -
     * by the object's name, and for {@code ...Form.<Name>} by the form's name as well, or the object's
     * other forms would answer too - while {@code modulePath} (a file path) does not reach it. Everything
     * is optional; with no
     * filter and {@code countOnly=false} the behaviour matches the old tool, but the list is capped at
     * {@code limit} to keep a large configuration's output bounded.
     */
    public ProblemReport reportProblems(String projectName, String fqn, String modulePath,
            String severity, boolean countOnly, int limit) throws CoreException {
        return reportProblems(projectName, fqn, modulePath, severity, countOnly, limit, null);
    }

    /**
     * As above, for a report taken right after {@link #refreshScope}: the refresh is echoed in the
     * report, and a hint still due points at the full clean instead of another refresh.
     */
    public ProblemReport reportProblems(String projectName, String fqn, String modulePath,
            String severity, boolean countOnly, int limit, RefreshResult refreshed)
            throws CoreException {
        return reportProblems(projectName, fqn, modulePath, severity, countOnly, limit, refreshed, null);
    }

    /**
     * Wait up to {@code waitSeconds} for the selected project(s) to report {@code modelReady=true},
     * waking up promptly when {@link IDerivedDataManager#waitAllComputations(long)} completes.
     */
    public ModelReadinessWait.Result waitForModelReady(String projectName, int waitSeconds) {
        if (waitSeconds <= 0) {
            return null;
        }
        Jobs.stage("waiting for model readiness");
        return ModelReadinessWait.await(() -> modelsReady(projectName), waitSeconds,
                ModelReadinessWait.DEFAULT_POLL_INTERVAL_MS, sliceMs -> {
                    long started = System.currentTimeMillis();
                    try {
                        IDerivedDataManagerProvider provider =
                                FormWriteGateway.coreService(IDerivedDataManagerProvider.class);
                        if (provider != null) {
                            for (IProject project : selectProjects(projectName)) {
                                long left = sliceMs - (System.currentTimeMillis() - started);
                                if (left <= 0L) {
                                    break;
                                }
                                IDerivedDataManager derived = provider.get(project);
                                if (derived != null && !derived.isAllComputed()) {
                                    derived.waitAllComputations(left);
                                }
                            }
                        }
                    } catch (RuntimeException | LinkageError ignored) {
                        // Fall through to bounded sleep when derived data service is unavailable.
                    }
                    long remaining = sliceMs - (System.currentTimeMillis() - started);
                    if (remaining > 0L && !modelsReady(projectName)) {
                        Thread.sleep(remaining);
                    }
                }, System::currentTimeMillis);
    }

    /**
     * Full problem report with optional preceding refresh or non-refresh readiness wait.
     */
    public ProblemReport reportProblems(String projectName, String fqn, String modulePath,
            String severity, boolean countOnly, int limit, RefreshResult refreshed,
            ModelReadinessWait.Result readinessWait)
            throws CoreException {
        Jobs.stage("reading validation problems");
        boolean modelReadyAtStart = modelsReady(projectName);
        List<Problem> all = new ArrayList<>(getProjectErrors(projectName));
        List<IProject> projects = selectProjects(projectName);
        java.util.Map<String, String> locations = new java.util.LinkedHashMap<>();
        for (IProject p : projects) {
            locations.put(p.getName(),
                    p.getLocation() == null ? null : p.getLocation().toOSString());
        }
        String pathPrefix = locationPrefix(fqn, modulePath);
        java.util.List<String> nameTokens = locationNames(fqn, modulePath);
        java.util.Set<String> sevFilter = ProblemFilter.severities(severity);
        for (IProject p : projects) {
            if (p.getLocation() == null) {
                continue;
            }
            java.nio.file.Path projectRoot = p.getLocation().toFile().toPath();
            java.nio.file.Path scanRoot = projectRoot.resolve("src");
            if (!java.nio.file.Files.exists(scanRoot)) {
                scanRoot = projectRoot;
            }
            if (pathPrefix != null && !pathPrefix.isBlank()) {
                java.nio.file.Path narrowed = projectRoot.resolve(pathPrefix);
                if (java.nio.file.Files.exists(narrowed)) {
                    scanRoot = narrowed;
                }
            }
            for (UnreadableFiles.Entry u : UnreadableFiles.scan(projectRoot, scanRoot, pathPrefix, nameTokens)) {
                Problem up = new Problem();
                up.project = p.getName();
                up.severity = "ERROR";
                up.message = UnreadableFiles.describe(u);
                up.resource = u.relativePath();
                up.filePath = u.relativePath();
                up.line = 0;
                up.source = "eclipse";
                up.markerType = "edtbridge.unreadableFile";
                all.add(up);
            }
        }
        int cap = (limit > 0) ? limit : 1000;
        ProblemReport r = new ProblemReport();
        r.project = projectName;
        r.countOnly = countOnly;
        r.limit = cap;
        r.totalBeforeFilter = all.size();
        r.locations = locations;
        boolean locationFilter = pathPrefix != null || !nameTokens.isEmpty();
        boolean pathOnly = modulePath != null && !modulePath.isBlank();
        IResourceLookup lookup = pathOnly ? FormWriteGateway.coreService(IResourceLookup.class) : null;
        java.util.Map<String, java.util.Map<Object, IResource>> fileCache = new java.util.HashMap<>();
        for (Problem p : all) {
            String resource = p.resource;
            if (pathOnly && p.edtMarker != null) {
                p.file = traceMarkerFile(p.edtMarker, lookup,
                        fileCache.computeIfAbsent(p.project, ignored -> new java.util.HashMap<>()));
                if (p.file != null) {
                    resource = p.file.getProjectRelativePath().toString();
                    p.filePath = resource;
                } else if (ProblemFilter.matchesSeverity(p.severity, sevFilter)) {
                    r.unresolvedEdtMarkers++;
                }
            }
            if (locationFilter && !ProblemFilter.matchesLocation(resource, pathPrefix, nameTokens)) {
                continue;
            }
            if ("ERROR".equalsIgnoreCase(p.severity)) {
                r.scopeErrors++;
            } else if ("WARNING".equalsIgnoreCase(p.severity)) {
                r.scopeWarnings++;
            } else {
                r.scopeInfos++;
            }
            if (!ProblemFilter.matchesSeverity(p.severity, sevFilter)) {
                continue;
            }
            r.total++;
            if ("ERROR".equalsIgnoreCase(p.severity)) {
                r.errors++;
            } else if ("WARNING".equalsIgnoreCase(p.severity)) {
                r.warnings++;
            } else {
                r.infos++;
            }
            if ("eclipse".equals(p.source)) {
                r.eclipse++;
            } else {
                r.edtCheck++;
            }
            if (!countOnly && r.problems.size() < cap) {
                r.problems.add(p);
            }
        }
        if (!countOnly && r.total > r.problems.size()) {
            r.truncated = true;
        }
        r.refreshed = refreshed;
        // Every listed problem is judged against its file, and the scope is checked for files
        // the workspace has not read: a marker outliving its cause is the defect this report
        // exists to expose, and a file holding problems nothing reports yet is its twin.
        finishFreshness(r, FormWriteGateway.coreService(IResourceLookup.class));
        boolean several = projects.size() > 1;
        java.util.Set<String> unseen = new java.util.LinkedHashSet<>();
        int unseenCount = 0;
        for (IProject p : projects) {
            UnseenFiles files = unseenFiles(p, pathPrefix, nameTokens);
            unseenCount += files.count;
            for (String path : files.paths) {
                unseen.add(several ? p.getName() + "/" + path : path);
            }
        }
        // A problem's file may lie outside the scope walked above - an EDT check marker matched
        // by object name sits wherever its object does - so the listed verdicts are added too.
        for (Problem p : r.problems) {
            if (p.unsynchronized && p.file != null) {
                String path = p.file.getProjectRelativePath().toString();
                if (unseen.add(several ? p.project + "/" + path : path)) {
                    unseenCount++;
                }
            }
        }
        r.unsynchronizedCount = unseenCount;
        for (String path : unseen) {
            if (r.unsynchronized.size() >= UNSYNCHRONIZED_LIST_CAP) {
                break;
            }
            r.unsynchronized.add(path);
        }
        int staleSchemas = 0;
        for (Problem problem : r.problems) {
            if (problem.stale && problem.filePath != null && problem.filePath.endsWith(".dcs")) staleSchemas++;
        }
        r.hint = MarkerFreshness.hint(Math.max(r.staleCount, 0), r.unsynchronizedCount,
                refreshed != null, staleSchemas, r.leftoverCount);
        if (!r.markerFreshnessComplete) {
            r.hint = appendHint(r.hint, "Marker freshness was not inspected for the full scope. "
                    + "Use countOnly=false and narrow fqn/modulePath or increase limit for a complete snapshot.");
        }
        for (ProjInfo pi : listProjectsDetailed()) {
            if (pi.open && (projectName == null || projectName.isBlank() || projectName.equals(pi.name))) {
                r.modelStatus.add(pi);
            }
        }
        r.modelReady = modelReadyAtStart && !r.modelStatus.isEmpty()
                && r.modelStatus.stream().allMatch(pi -> !pi.dtProject || pi.modelReady);
        r.readinessWait = readinessWait;
        r.diagnostics = ProjectProgress.report(projectName, r.totalBeforeFilter, r.modelReady,
                refreshed == null ? null : refreshed.validationCompleted,
                refreshed == null ? null : refreshed.settled, refreshed == null ? -1 : refreshed.quietPolls);
        if (!r.modelReady) {
            int requestedWait = readinessWait != null ? readinessWait.requestedSeconds() : 0;
            r.hint = appendHint(r.hint, ModelReadinessWait.notReadyHint(
                    r.total, requestedWait, readinessWait,
                    activeJobSummaries(r.diagnostics), pendingModelSummaries(r.modelStatus)));
        }
        if (r.unresolvedEdtMarkers > 0) {
            r.hint = appendHint(r.hint, "Some EDT markers could not be traced to files; modulePath coverage "
                    + "is incomplete. Use fqn to include object-presentation markers.");
        }
        return r;
    }

    @SuppressWarnings("unchecked")
    private static List<String> activeJobSummaries(java.util.Map<String, Object> diagnostics) {
        List<String> out = new ArrayList<>();
        if (diagnostics == null) {
            return out;
        }
        Object jobsObj = diagnostics.get("backgroundJobs");
        if (!(jobsObj instanceof java.util.Map<?, ?> jobs)) {
            return out;
        }
        Object activeObj = jobs.get("active");
        if (!(activeObj instanceof List<?> active)) {
            return out;
        }
        for (Object item : active) {
            if (item instanceof java.util.Map<?, ?> map) {
                Object name = map.get("name");
                Object state = map.get("state");
                if (name != null && !String.valueOf(name).isBlank()) {
                    out.add(state != null ? name + " (" + state + ")" : String.valueOf(name));
                }
            }
        }
        return out;
    }

    private static List<String> pendingModelSummaries(List<ProjInfo> modelStatus) {
        List<String> out = new ArrayList<>();
        if (modelStatus == null) {
            return out;
        }
        for (ProjInfo pi : modelStatus) {
            if (pi == null || !pi.dtProject || pi.modelReady) {
                continue;
            }
            String detail = null;
            if (pi.diagnostics != null && pi.diagnostics.get("derivedData") instanceof java.util.Map<?, ?> dd
                    && Boolean.TRUE.equals(dd.get("available"))) {
                Object stage = dd.get("activeStage");
                Object status = dd.get("pipelineStatus");
                if (stage != null || status != null) {
                    detail = (stage != null ? stage : "unknown") + "/" + (status != null ? status : "unknown");
                }
            }
            if (detail == null && pi.modelHint != null && !pi.modelHint.isBlank()) {
                detail = pi.modelHint;
            }
            if (detail != null) {
                out.add(pi.name + ": " + detail);
            }
        }
        return out;
    }

    private static String appendHint(String current, String extra) {
        return current == null ? extra : current + " " + extra;
    }

    /** How many unsynchronized paths a report lists; the count says the rest. */
    private static final int UNSYNCHRONIZED_LIST_CAP = 50;

    /**
     * The project-relative path prefix a narrowing addresses: the module path as given, or the
     * object's source folder; null when nothing narrows or the FQN has an unknown shape.
     */
    private static String locationPrefix(String fqn, String modulePath) {
        if (modulePath != null && !modulePath.isBlank()) {
            return modulePath.replace('\\', '/').trim();
        }
        if (fqn != null && !fqn.isBlank()) {
            String folder = MetadataPaths.objectFolder(fqn);
            return (folder == null) ? null : "src/" + folder;
        }
        return null;
    }

    /**
     * The names an fqn narrowing also matches by presentation - the object's, plus the form's when the
     * fqn names one; empty for a path narrowing, which reaches no presentation at all.
     */
    private static java.util.List<String> locationNames(String fqn, String modulePath) {
        if (modulePath != null && !modulePath.isBlank()) {
            return java.util.List.of();
        }
        return (fqn != null && !fqn.isBlank()) ? MetadataPaths.nameTokens(fqn) : java.util.List.of();
    }

    /**
     * Judge the listed problems against their files. Only the listed ones: for an Eclipse marker
     * the check is a stat of its file, but an EDT check marker sits on an OBJECT and must first
     * be traced to a file, and tracing the thousands the filter dropped would cost more than the
     * report is worth. So the stale count covers what the caller reads - which is what the
     * caller acts on.
     */
    static void finishFreshness(ProblemReport report, IResourceLookup lookup) {
        report.markerFreshnessComplete = (!report.countOnly || report.total == 0) && !report.truncated;
        if (report.countOnly) return;
        judgeFreshness(report.problems, lookup);
        report.staleCount = 0;
        report.leftoverCount = 0;
        int unresolvedEdt = 0;
        for (Problem problem : report.problems) {
            if (problem.stale) report.staleCount++;
            if (problem.leftover) report.leftoverCount++;
            if (problem.file == null) {
                report.markerFreshnessComplete = false;
                if (problem.edtMarker != null || "edt-check".equals(problem.source)) unresolvedEdt++;
            }
        }
        report.unresolvedEdtMarkers = Math.max(report.unresolvedEdtMarkers, unresolvedEdt);
    }

    private static void judgeFreshness(List<Problem> listed, IResourceLookup lookup) {
        if (listed.isEmpty()) {
            return;
        }
        java.util.Map<Object, IResource> byObject = new java.util.HashMap<>();
        java.util.Map<IResource, long[]> stamps = new java.util.HashMap<>();
        // When EDT last checked each file: the newest marker it created there. A marker older than the change of a
        // file EDT checked after that change was not renewed by that check.
        java.util.Map<IResource, Long> checked = new java.util.HashMap<>();
        for (Problem p : listed) {
            IResource res = p.file;
            if (res == null && p.edtMarker != null) {
                res = traceMarkerFile(p.edtMarker, lookup, byObject);
                p.file = res;
                if (res != null) {
                    p.filePath = res.getProjectRelativePath().toString();
                }
            }
            if (res != null && p.edtMarker != null) {
                checked.merge(res, p.markerCreatedAt, Math::max);
            }
        }
        for (Problem p : listed) {
            IResource res = p.file;
            if (res == null) {
                continue;
            }
            long[] stamp = stamps.computeIfAbsent(res, file -> new long[] {
                diskStamp(file), file.isSynchronized(IResource.DEPTH_ZERO) ? 1L : 0L });
            long checkedAt = p.edtMarker == null ? 0L : Math.max(checked.getOrDefault(res, 0L),
                    CheckedFiles.checkedAt(res.getProject().getName(), res.getProjectRelativePath().toString()));
            MarkerFreshness.Verdict verdict =
                    MarkerFreshness.judge(p.markerCreatedAt, stamp[0], stamp[1] == 1L, checkedAt);
            p.stale = verdict.stale;
            p.unsynchronized = verdict.unsynchronized;
            p.leftover = verdict.leftover;
            p.fileModifiedAt = stamp[0];
        }
    }

    /**
     * The file behind an EDT check marker. A marker on a plain EObject carries the object's URI,
     * and a platform URI names the file outright - no object is loaded for it. A marker on a BM
     * object is asked for its object, and the object for its file. Cached by object id, since
     * one object usually carries several problems. Null when nothing traces.
     */
    static IResource traceMarkerFile(Marker mk, IResourceLookup lookup,
            java.util.Map<Object, IResource> byObject) {
        Object key = null;
        try {
            key = mk.getMarkerObjectId();
        } catch (RuntimeException ignored) {
            // no id - no cache
        }
        if (key != null && byObject.containsKey(key)) {
            return byObject.get(key);
        }
        IResource res = null;
        try {
            if (mk instanceof PlainEObjectMarker) {
                URI uri = ((PlainEObjectMarker) mk).getURI();
                if (uri != null && uri.isPlatformResource()) {
                    res = ResourcesPlugin.getWorkspace().getRoot().findMember(
                            new org.eclipse.core.runtime.Path(uri.toPlatformString(true)));
                } else if (uri != null && lookup != null) {
                    res = lookup.getPlatformResource(uri);
                }
            }
            if (res == null && lookup != null) {
                java.util.function.Function<EObject, IFile> toFile =
                        object -> (object == null) ? null : lookup.getPlatformResource(object);
                res = mk.provideObject(toFile);
            }
        } catch (Throwable t) {
            // an object the model no longer has, or a store without the API: unjudged, not broken
            res = null;
        }
        if (key != null) {
            byObject.put(key, res);
        }
        return res;
    }

    /** The file's last write on disk, epoch ms; 0 when it is not there or has no location. */
    private static long diskStamp(IResource res) {
        return (res.getLocation() == null) ? 0L : res.getLocation().toFile().lastModified();
    }

    /**
     * The workspace resource a narrowing addresses: the file or folder at the path when the
     * workspace knows it, else the nearest ancestor it does know - a file new on disk has no
     * resource yet, and its parent is where the workspace will notice it - and the project
     * itself when nothing narrows.
     */
    private static IResource scopeResource(IProject p, String pathPrefix) {
        if (pathPrefix == null || pathPrefix.isBlank()) {
            return p;
        }
        IPath path = new org.eclipse.core.runtime.Path(pathPrefix.replace('\\', '/').trim());
        while (path.segmentCount() > 0) {
            IResource member = p.findMember(path);
            if (member != null) {
                return member;
            }
            path = path.removeLastSegments(1);
        }
        return p;
    }

    /**
     * Resources the synchronization check and the refresh leave alone: the version control
     * folders, which change on every git operation and are validated by nobody, and whatever
     * the workspace itself marks as derived, hidden or team-private.
     */
    private static boolean leftAlone(IResource res) {
        String name = res.getName();
        return res.isDerived() || res.isHidden() || res.isTeamPrivateMember()
                || ".git".equals(name) || ".svn".equals(name) || ".hg".equals(name);
    }

    /** Files the workspace has not read, under one scope: the first few and the full count. */
    static final class UnseenFiles {
        final List<String> paths = new ArrayList<>();
        int count;

        void noteNew(String path, String pathPrefix, java.util.List<String> nameTokens) {
            int before = paths.size();
            note(path, pathPrefix, nameTokens);
            if (paths.size() > before) {
                paths.set(paths.size() - 1, path + " (new on disk)");
            }
        }

        void note(String path, String pathPrefix, java.util.List<String> nameTokens) {
            if ((pathPrefix != null || !nameTokens.isEmpty())
                    && !ProblemFilter.matchesLocation(path, pathPrefix, nameTokens)) {
                return;
            }
            count++;
            if (paths.size() < UNSYNCHRONIZED_LIST_CAP) {
                paths.add(path);
            }
        }
    }

    /**
     * Files under the scope whose last write the workspace has not read: changed, deleted, or new
     * on disk. With nothing to narrow, the scope is what validation reads - the sources folder.
     * Each root is first asked as a whole - Eclipse walks it in one pass and stops at the first
     * mismatch - so a tree that is in step costs one walk and no list; only a root that is off is
     * walked file by file. A file new on disk has no resource to visit: it shows as a name its
     * folder lists on disk and the workspace does not.
     */
    private static UnseenFiles unseenFiles(IProject p, String pathPrefix,
            java.util.List<String> nameTokens)
            throws CoreException {
        UnseenFiles found = new UnseenFiles();
        IResource scope = scopeResource(p, pathPrefix);
        List<IResource> roots = (scope == p) ? validatedRoots(p) : List.of(scope);
        for (IResource root : roots) {
            if (root.isSynchronized(IResource.DEPTH_INFINITE)) {
                continue;
            }
            root.accept(res -> {
                if (res != root && leftAlone(res)) {
                    return false;
                }
                if (res.getType() == IResource.FILE) {
                    if (!res.isSynchronized(IResource.DEPTH_ZERO)) {
                        found.note(res.getProjectRelativePath().toString(), pathPrefix, nameTokens);
                    }
                    return false;
                }
                noteNewOnDisk((IContainer) res, found, pathPrefix, nameTokens);
                return true;
            });
        }
        return found;
    }

    /**
     * What validation reads of a whole project: its sources folder. The rest of the tree has no
     * marker to go stale - the build output of an external object project (bin/, rewritten by EDT
     * around the workspace on every dump) was reported as unsynchronized before this, and the
     * hint then told the caller to revalidate a file nobody validates. A project laid out without
     * a sources folder falls back to every member that is not left alone.
     */
    private static List<IResource> validatedRoots(IProject p) throws CoreException {
        IResource sources = p.findMember("src");
        if (sources != null) {
            return List.of(sources);
        }
        List<IResource> roots = new ArrayList<>();
        for (IResource member : p.members()) {
            if (!leftAlone(member)) {
                roots.add(member);
            }
        }
        return roots;
    }

    /** Names a folder lists on disk and the workspace has no resource for: files new on disk. */
    private static void noteNewOnDisk(IContainer folder, UnseenFiles found, String pathPrefix,
            java.util.List<String> nameTokens) {
        if (folder.getLocation() == null) {
            return;
        }
        String[] onDisk = folder.getLocation().toFile().list();
        if (onDisk == null) {
            return;
        }
        for (String name : onDisk) {
            if (folder.findMember(name) == null && !".git".equals(name) && !".svn".equals(name)
                    && !".hg".equals(name)) {
                found.noteNew(folder.getProjectRelativePath().append(name).toString(),
                        pathPrefix, nameTokens);
            }
        }
    }

    /** Outcome of {@link #refreshScope}: what was re-read from disk and what the rebuild cost. */
    public static final class RefreshResult {
        public boolean validationRequested;
        public boolean validationCompleted;
        public List<String> validationTargets = new ArrayList<>();
        public String validationMode;
        /** What was refreshed: a project-relative path, or the project name for a whole project. */
        public List<String> resources = new ArrayList<>();
        public long refreshMs;
        public long buildMs;
        public long waitMs;
        /** Whether the problem count settled within the wait - see ValidationSettle. */
        public boolean settled;
        /** Whether explicitly requested object checks completed. */
        public boolean sawValidation;
        public int quietPolls;
        public java.util.Map<String, Object> diagnostics;
        public String warning;
    }

    static String validationFqn(String fqn, String modulePath) {
        if (fqn != null && !fqn.isBlank()) {
            String exact = fqn.trim();
            if (modulePath != null && !modulePath.isBlank()) {
                String fileOwner = validationFqn(null, modulePath);
                if (fileOwner == null || !fileOwner.equalsIgnoreCase(exact)) return null;
            }
            return exact;
        }
        if (modulePath == null || modulePath.isBlank()) return null;
        String path = modulePath.trim().replace('\\', '/');
        if (path.startsWith("/") || path.contains(":")) return null;
        String[] parts = path.split("/");
        for (String part : parts) {
            if (part.isBlank() || ".".equals(part) || "..".equals(part)) return null;
        }
        int start = parts.length > 0 && "src".equals(parts[0]) ? 1 : 0;
        if (parts.length - start < 2) return null;
        String type = MetadataPaths.TYPE_BY_FOLDER.get(parts[start]);
        if (type == null) return null;
        String owner = type + "." + parts[start + 1];
        if (parts.length - start >= 4 && "Forms".equals(parts[start + 2])) {
            return owner + ".Form." + parts[start + 3];
        }
        return owner;
    }

    static Object validationObject(IBmTransaction transaction, String fqn) {
        Object indexed = transaction.getTopObjectByFqn(fqn);
        if (indexed == null && fqn.contains(".Form.")) {
            return FormWriteGateway.resolveForm(transaction, fqn);
        }
        return indexed;
    }

    static RefreshResult revalidateObject(IProject project, String fqn, IBmModel model,
            ICheckScheduler scheduler, ICheckRepository repository, IDerivedDataManager derived,
            IProgressMonitor monitor, long timeoutMs) {
        return revalidateObject(project, fqn, null, null, model, scheduler, repository, derived,
                monitor, timeoutMs);
    }

    static RefreshResult revalidateObject(IProject project, String fqn, String modulePath,
            IResource scopeResource, IBmModel model, ICheckScheduler scheduler,
            ICheckRepository repository, IDerivedDataManager derived, IProgressMonitor monitor,
            long timeoutMs) {
        RefreshResult result = new RefreshResult();
        result.validationMode = "objectChecks";
        if (fqn == null || fqn.isBlank() || model == null || scheduler == null
                || repository == null || derived == null) {
            result.warning = "Object validation services or the exact target are unavailable; "
                    + "no whole-project check was requested.";
            return result;
        }
        try {
            if (repository.isMassiveCheckProcessDisabled(project)) {
                result.warning = "Automatic checks are disabled for this project; "
                        + "validation settings were preserved.";
                return result;
            }
            Jobs.stage("scheduling object validation");
            model.executeReadonlyTask(new AbstractBmTask<Void>("edt-bridge.refresh.validateObject") {
                @Override
                public Void execute(IBmTransaction transaction, IProgressMonitor taskMonitor) {
                    if (!transaction.isReadOnly()) {
                        throw new IllegalStateException("Object validation requires a read-only transaction");
                    }
                    Object resolved = validationObject(transaction, fqn);
                    if (!(resolved instanceof IBmObject object) || object.bmGetId() == IBmObject.BM_NULL_ID) {
                        result.warning = "Object not found in the project model: " + fqn
                                + " - it is not part of this project (in an extension, adopt it with"
                                + " edt_adopt_object first); no whole-project check was requested.";
                        return null;
                    }
                    java.util.Set<Object> targets = new java.util.LinkedHashSet<>();
                    FormValidationSupport.collectTargets(project, resolved, modulePath, scopeResource, targets);
                    // An empty check set means all applicable checks, but this target list is never empty.
                    scheduler.scheduleValidation(project, java.util.Set.of(), java.util.List.copyOf(targets), false,
                            transaction, monitor);
                    result.validationRequested = true;
                    result.validationTargets.add(fqn);
                    return null;
                }
            });
            if (result.validationRequested) {
                Jobs.stage("waiting for object validation");
                result.validationCompleted = timeoutMs > 0 && derived.waitAllComputations(timeoutMs)
                        && derived.isAllComputed();
                result.sawValidation = result.validationCompleted;
                if (result.validationCompleted) {
                    FormValidationSupport.acknowledgeForms(project.getName(), java.util.List.of(fqn));
                } else {
                    result.warning = "The requested object checks did not finish within the validation "
                            + "wait; the problem report is incomplete.";
                }
            }
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            result.warning = "The object-validation wait was interrupted; the problem report is incomplete.";
        } catch (RuntimeException | LinkageError failure) {
            result.warning = "Object validation failed: " + failureDescription(failure);
        }
        return result;
    }

    private static RefreshResult revalidatePendingForms(IProject project,
            java.util.Set<String> pendingForms, IBmModel model, ICheckScheduler scheduler,
            ICheckRepository repository, IDerivedDataManager derived, IProgressMonitor monitor,
            long timeoutMs) throws InterruptedException {
        RefreshResult result = new RefreshResult();
        if (pendingForms.isEmpty() || model == null || scheduler == null || repository == null
                || derived == null || repository.isMassiveCheckProcessDisabled(project)) {
            result.validationCompleted = true;
            return result;
        }
        java.util.List<String> scheduled = new ArrayList<>();
        model.executeReadonlyTask(new AbstractBmTask<Void>("edt-bridge.refresh.validateModifiedForms") {
            @Override
            public Void execute(IBmTransaction transaction, IProgressMonitor taskMonitor) {
                java.util.Set<Object> targets = new java.util.LinkedHashSet<>();
                for (String formFqn : pendingForms) {
                    Object resolved = validationObject(transaction, formFqn);
                    if (resolved instanceof IBmObject bm && bm.bmGetId() != IBmObject.BM_NULL_ID) {
                        FormValidationSupport.collectTargets(project, resolved, null, null, targets);
                        scheduled.add(formFqn);
                    }
                }
                if (!targets.isEmpty()) {
                    scheduler.scheduleValidation(project, java.util.Set.of(), java.util.List.copyOf(targets), false,
                            transaction, monitor);
                    result.validationRequested = true;
                    result.validationTargets.addAll(scheduled);
                }
                return null;
            }
        });
        if (!result.validationRequested) {
            FormValidationSupport.acknowledgeForms(project.getName(), pendingForms);
            result.validationCompleted = true;
            return result;
        }
        Jobs.stage("waiting for modified form validation");
        result.validationCompleted = timeoutMs > 0 && derived.waitAllComputations(timeoutMs)
                && derived.isAllComputed();
        if (result.validationCompleted) {
            FormValidationSupport.acknowledgeForms(project.getName(), scheduled);
        }
        return result;
    }

    /**
     * Re-read resources and run an incremental build. A narrowed metadata scope also requests
     * active checks for its exact BM top object in a read-only transaction, then waits for the
     * project's derived-data pipeline and a stable problem count. A failed target resolution never
     * becomes a whole-project check. Without a narrowing, only the incremental build is requested.
     *
     * <p>A project with no build state yet - never built in this session - gets a full build from
     * the same call: that is how Eclipse answers an incremental request it cannot honour.
     *
     * @param projectName project, or null for every open project
     * @param fqn         object narrowing, as for {@link #reportProblems}
     * @param modulePath  path narrowing, as for {@link #reportProblems}
     * @param waitSeconds how long to wait for validation to settle after the build
     */
    public RefreshResult refreshScope(String projectName, String fqn, String modulePath,
            int waitSeconds) throws CoreException {
        RefreshResult r = new RefreshResult();
        List<IProject> projects = selectProjects(projectName);
        String pathPrefix = locationPrefix(fqn, modulePath);
        IProgressMonitor monitor = JobProgressMonitor.create();
        boolean several = projects.size() > 1;
        long started = System.currentTimeMillis();
        Jobs.stage("refreshing project resources");
        boolean allSyncedBefore = !projects.isEmpty();
        for (IProject p : projects) {
            IResource scope = scopeResource(p, pathPrefix);
            if (scope == p) {
                for (IResource root : validatedRoots(p)) {
                    if (!root.isSynchronized(IResource.DEPTH_INFINITE)) {
                        allSyncedBefore = false;
                    }
                }
                // Depth one first, so a sources folder new at the root is discovered; then what
                // validation reads, in full - the same roots the synchronization check walks.
                p.refreshLocal(IResource.DEPTH_ONE, monitor);
                for (IResource root : validatedRoots(p)) {
                    root.refreshLocal(IResource.DEPTH_INFINITE, monitor);
                }
                r.resources.add(p.getName());
            } else {
                if (!scope.isSynchronized(IResource.DEPTH_INFINITE)) {
                    allSyncedBefore = false;
                }
                scope.refreshLocal(IResource.DEPTH_INFINITE, monitor);
                String path = scope.getProjectRelativePath().toString();
                r.resources.add(several ? p.getName() + "/" + path : path);
            }
        }
        r.refreshMs = System.currentTimeMillis() - started;
        long building = System.currentTimeMillis();
        try {
            Jobs.stage("running the incremental build");
            for (IProject p : projects) {
                p.build(IncrementalProjectBuilder.INCREMENTAL_BUILD, monitor);
            }
            Job.getJobManager().join(ResourcesPlugin.FAMILY_MANUAL_BUILD, monitor);
            Job.getJobManager().join(ResourcesPlugin.FAMILY_AUTO_BUILD, monitor);
        } catch (CoreException | InterruptedException | RuntimeException e) {
            if (e instanceof InterruptedException) {
                Thread.currentThread().interrupt();
            }
            r.warning = "build failed: " + GatewaySupport.describeCause(e);
        }
        r.buildMs = System.currentTimeMillis() - building;
        long waiting = System.currentTimeMillis();
        long deadline = waiting + (waitSeconds > 0 ? waitSeconds : 120) * 1000L;
        boolean narrowed = fqn != null && !fqn.isBlank() || modulePath != null && !modulePath.isBlank();
        String target = validationFqn(fqn, modulePath);
        r.validationMode = narrowed ? "objectChecks" : "incrementalBuild";
        r.validationCompleted = !projects.isEmpty() && r.warning == null;
        if (narrowed && target == null) {
            r.validationCompleted = false;
            r.warning = appendHint(r.warning, "The narrowed scope cannot be resolved to an exact BM object; "
                    + "no whole-project check was requested.");
        } else if (r.warning == null) {
            try {
                IBmModelManager models = ServiceAccess.get(IBmModelManager.class);
                IDerivedDataManagerProvider provider =
                        FormWriteGateway.coreService(IDerivedDataManagerProvider.class);
                ICheckScheduler scheduler = ServiceAccess.get(ICheckScheduler.class);
                ICheckRepository checks = ServiceAccess.get(ICheckRepository.class);
                for (IProject project : projects) {
                    IDerivedDataManager derived = provider == null ? null : provider.get(project);
                    if (narrowed) {
                        RefreshResult validation = revalidateObject(project, target, modulePath,
                                scopeResource(project, pathPrefix),
                                models == null ? null : models.getModel(project), scheduler, checks,
                                derived, monitor, deadline - System.currentTimeMillis());
                        r.validationRequested |= validation.validationRequested;
                        r.validationCompleted &= validation.validationCompleted;
                        r.validationTargets.addAll(validation.validationTargets);
                        if (validation.warning != null) r.warning = appendHint(r.warning, validation.warning);
                    } else {
                        java.util.Set<String> pendingForms = FormValidationSupport.pendingForms(project.getName());
                        if (!pendingForms.isEmpty()) {
                            RefreshResult pending = revalidatePendingForms(project, pendingForms,
                                    models == null ? null : models.getModel(project), scheduler, checks,
                                    derived, monitor, deadline - System.currentTimeMillis());
                            r.validationRequested |= pending.validationRequested;
                            r.validationCompleted &= pending.validationCompleted;
                            r.validationTargets.addAll(pending.validationTargets);
                        }
                        Jobs.stage("waiting for background validation");
                        long remaining = deadline - System.currentTimeMillis();
                        r.validationCompleted &= derived != null && remaining > 0
                                && derived.waitAllComputations(remaining) && derived.isAllComputed();
                    }
                }
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                r.validationCompleted = false;
                r.warning = appendHint(r.warning, "The validation wait was interrupted.");
            } catch (RuntimeException | LinkageError failure) {
                r.validationCompleted = false;
                r.warning = appendHint(r.warning, "Validation unavailable: " + failureDescription(failure));
            }
        }
        boolean fastSettle = allSyncedBefore && !narrowed && !r.validationRequested
                && r.validationCompleted && r.buildMs < 500
                && Job.getJobManager().isIdle() && modelsReady(projectName);
        ValidationSettle settle = fastSettle ? ValidationSettle.immediate() : new ValidationSettle();
        r.settled = r.validationCompleted && awaitSettle(projectName, settle,
                Math.max(0L, deadline - System.currentTimeMillis()), 1000L,
                () -> Job.getJobManager().isIdle());
        r.waitMs = System.currentTimeMillis() - waiting;
        r.quietPolls = settle.quietPolls();
        r.diagnostics = ProjectProgress.report(projectName, settle.problems(), modelsReady(projectName),
                r.validationCompleted, r.settled, r.quietPolls);
        r.sawValidation = r.validationRequested && r.validationCompleted;
        if (!r.settled && r.warning == null) {
            r.warning = (r.warning == null ? "" : r.warning + "; ")
                    + "Validation completion or a stable problem count was not established; re-read without refresh.";
        }
        return r;
    }

    /**
     * Poll the problem count until it settles or the time runs out; true when it settled. See
     * {@link ValidationSettle} for why a count that merely stopped changing is not enough.
     */
    private boolean awaitSettle(String projectName, ValidationSettle settle, long limitMs,
            long pollMs, BooleanSupplier idle) {
        Jobs.stage("waiting for the problem count to stabilize");
        long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(limitMs);
        long remaining;
        while ((remaining = deadline - System.nanoTime()) > 0 && !Jobs.cancelRequested()) {
            boolean stable = idle.getAsBoolean() && modelsReady(projectName);
            int count = countProblems(projectName);
            ProjectProgress.observeCount(projectName, count);
            if (settle.poll(count, stable)) {
                return true;
            }
            try {
                TimeUnit.NANOSECONDS.sleep(Math.min(remaining, TimeUnit.MILLISECONDS.toNanos(pollMs)));
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                return false;
            }
        }
        return false;
    }


    /**
     * Read EDT check markers from EDT's marker store (IMarkerManager) for one project. Returns empty
     * on any failure (headless CLI without the service, API mismatch) so Eclipse markers still work.
     */
    private List<Problem> readEdtCheckMarkers(IProject p) {
        List<Problem> out = new ArrayList<>();
        try {
            IMarkerManager mgr = ServiceAccess.get(IMarkerManager.class);
            if (mgr == null) {
                return out;
            }
            mgr.markers(MarkerFilter.createProjectFilter(p)).forEach(mk -> {
                MarkerSeverity ms = mk.getSeverity();
                if (ms == null || ms == MarkerSeverity.NONE) {
                    return;
                }
                Problem pr = new Problem();
                pr.project = p.getName();
                pr.edtSeverity = ms.name();
                pr.severity = mapEdtSeverity(ms);
                pr.message = mk.getMessage();
                pr.checkId = mk.getCheckId();
                pr.sourceType = mk.getSourceType();
                // Not every check id is documented: some markers carry a short code (SU200) that no
                // bundle resource knows, so whatever the check attached itself is the only other
                // handle on "which rule is this".
                try {
                    com._1c.g5.v8.dt.validation.marker.IExtraInfoMap extra = mk.getExtraInfo();
                    if (extra != null && !extra.isEmpty()) {
                        java.util.Map<String, String> copy = new java.util.LinkedHashMap<>();
                        extra.forEach((k, v) -> copy.put(String.valueOf(k), String.valueOf(v)));
                        pr.extraInfo = copy;
                    }
                } catch (Throwable noExtra) {
                    // older marker store - nothing to add
                }
                pr.location = mk.getLocation();
                pr.resource = mk.getObjectPresentation();
                pr.line = parseLine(mk.getLocation());
                try {
                    pr.markerCreatedAt = mk.getCreatedAt();
                } catch (Throwable noTime) {
                    // older marker store - judged by synchronization alone
                    pr.markerCreatedAt = 0;
                }
                pr.edtMarker = mk;
                pr.source = "edt-check";
                out.add(pr);
            });
        } catch (Throwable t) {
            // EDT marker store unavailable / API mismatch – keep Eclipse markers only.
        }
        return out;
    }

    /** Map EDT's 1C grade to the ERROR/WARNING/INFO buckets project_errors already uses. */
    private static String mapEdtSeverity(MarkerSeverity ms) {
        switch (ms) {
            case ERRORS:
            case BLOCKER:
            case CRITICAL:
                return "ERROR";
            case MAJOR:
            case MINOR:
                return "WARNING";
            default:
                return "INFO"; // TRIVIAL
        }
    }

    /** Pull a line number out of an EDT location like "строка 8" / "line 8"; -1 if none. */
    private static int parseLine(String location) {
        if (location == null) {
            return -1;
        }
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("(\\d+)").matcher(location);
        return m.find() ? Integer.parseInt(m.group(1)) : -1;
    }

    /** Names of the currently open workspace projects (for the status dashboard). */
    public List<String> listOpenProjects() {
        List<String> out = new ArrayList<>();
        for (IProject p : ResourcesPlugin.getWorkspace().getRoot().getProjects()) {
            if (p.isOpen()) {
                out.add(p.getName());
            }
        }
        return out;
    }

    /** An open workspace project: name, disk location, nature ids, and whether it is a 1C:EDT project. */
    public static final class ProjInfo {
        public String name;
        public String location;            // absolute path on disk (null if unavailable)
        public boolean open;
        public boolean dtProject;          // has a 1C:EDT (DT) nature / a BM model
        public List<String> natures = new ArrayList<>();
        public List<String> rootFqns = new ArrayList<>();
        public boolean modelPresent;
        public boolean modelReady;
        public boolean derivedDataPending;
        public String modelHint;
        public java.util.Map<String, Object> diagnostics;
    }

    /** Default bounded wait for core EDT OSGi services during headless cold start (ms). */
    public static final long DEFAULT_SERVICE_WAIT_MILLIS = 15_000L;
    public static final long SERVICE_POLL_MILLIS = 250L;

    /** Non-blocking check whether core EDT OSGi services (IBmModelManager) are registered. */
    public boolean servicesReady() {
        return bmModelManagerNow() != null;
    }

    /** Non-blocking lookup of IBmModelManager; null when not registered yet. */
    public static IBmModelManager bmModelManagerNow() {
        return ServiceWait.tryGet(() -> ServiceAccess.get(IBmModelManager.class));
    }

    /** Configured bounded wait for cold-start OSGi service registration, in milliseconds. */
    public static long serviceWaitMillis() {
        String configured = System.getProperty("edt.bridge.serviceWaitMs");
        if (configured != null && !configured.isBlank()) {
            try {
                return Math.max(0L, Long.parseLong(configured.trim()));
            } catch (NumberFormatException ignored) {
                // fall back to default
            }
        }
        return DEFAULT_SERVICE_WAIT_MILLIS;
    }

    /**
     * Obtain {@link IBmModelManager}, waiting briefly during headless cold start when the HTTP
     * server activates before Equinox DS registers the service.
     */
    public static IBmModelManager awaitBmModelManager() {
        return awaitBmModelManager(() -> ServiceAccess.get(IBmModelManager.class),
                serviceWaitMillis(), SERVICE_POLL_MILLIS);
    }

    static IBmModelManager awaitBmModelManager(java.util.function.Supplier<IBmModelManager> lookup,
            long timeoutMillis, long pollMillis) {
        try {
            IBmModelManager mm = ServiceWait.await(lookup, timeoutMillis, pollMillis);
            if (mm != null) {
                return mm;
            }
            throw new IllegalStateException(ServiceWait.unavailableMessage("IBmModelManager", timeoutMillis));
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException(
                    "Interrupted while waiting for EDT core services (IBmModelManager); retry the call.",
                    interrupted);
        }
    }

    /**
     * List workspace projects with names, disk paths and natures. Lets a caller discover what is
     * addressable (e.g. which project name maps to which folder on disk) without guessing.
     */
    public List<ProjInfo> listProjectsDetailed() {
        return listProjectsDetailed(awaitBmModelManager());
    }

    /**
     * Non-blocking variant for {@code GET /status}: never waits for {@link IBmModelManager} so the
     * bounded status read answers immediately during cold start.
     */
    public List<ProjInfo> listProjectsDetailedImmediate() {
        IBmModelManager mm = bmModelManagerNow();
        if (mm == null) {
            throw new IllegalStateException(ServiceWait.unavailableMessage("IBmModelManager", 0L));
        }
        return listProjectsDetailed(mm);
    }

    private List<ProjInfo> listProjectsDetailed(IBmModelManager mm) {
        List<ProjInfo> out = new ArrayList<>();
        for (IProject p : ResourcesPlugin.getWorkspace().getRoot().getProjects()) {
            ProjInfo pi = new ProjInfo();
            pi.name = p.getName();
            pi.open = p.isOpen();
            if (p.getLocation() != null) {
                pi.location = p.getLocation().toOSString();
            }
            if (p.isOpen()) {
                try {
                    for (String nat : p.getDescription().getNatureIds()) {
                        pi.natures.add(nat);
                        if (nat.contains("com._1c.g5.v8.dt") || nat.toLowerCase().contains("dtproject")) {
                            pi.dtProject = true;
                        }
                    }
                } catch (CoreException ignored) {
                    // description unavailable
                }
                if (!pi.dtProject && mm != null) {
                    try {
                        pi.dtProject = mm.getModel(p) != null;
                    } catch (RuntimeException ignored) {
                        // no BM model
                    }
                }
                if (p.getLocation() != null) {
                    discoverExternalRootFqns(p.getLocation().toFile().toPath(), pi.rootFqns);
                }
            }
            if (pi.open && pi.dtProject) {
                Boolean locked = null;
                Boolean computed = null;
                IDerivedDataManager derived = null;
                String unavailable = null;
                try {
                    var model = mm == null ? null : mm.getModel(p);
                    pi.modelPresent = model != null && !model.isDisposed();
                    if (pi.modelPresent) {
                        IDerivedDataManagerProvider provider =
                                FormWriteGateway.coreService(IDerivedDataManagerProvider.class);
                        derived = provider == null ? null : provider.get(p);
                        computed = derived == null ? null : derived.isAllComputed();
                        pi.derivedDataPending = !Boolean.TRUE.equals(computed);
                        locked = mm.isLocked(p);
                        pi.modelReady = !locked && !pi.derivedDataPending;
                    }
                    if (!pi.modelReady) {
                        pi.modelHint = !pi.modelPresent ? "The BM model is not loaded"
                                : Boolean.TRUE.equals(locked) ? "The BM model is locked"
                                : computed == null ? "Derived data state is unavailable" : "Derived data is pending";
                    }
                } catch (RuntimeException | LinkageError e) {
                    unavailable = e.getClass().getSimpleName();
                    pi.modelHint = "Model readiness unavailable: " + unavailable;
                }
                pi.diagnostics = ProjectProgress.model(p, pi.modelPresent, locked, computed, derived, unavailable);
            }
            out.add(pi);
        }
        return out;
    }

    private static void discoverExternalRootFqns(java.nio.file.Path projectRoot, List<String> out) {
        String[][] kinds = {
            {"ExternalDataProcessors", "ExternalDataProcessor"},
            {"ExternalReports", "ExternalReport"}
        };
        java.nio.file.Path src = projectRoot.resolve("src");
        if (!java.nio.file.Files.isDirectory(src)) {
            return;
        }
        for (String[] pair : kinds) {
            java.nio.file.Path dir = src.resolve(pair[0]);
            if (!java.nio.file.Files.isDirectory(dir)) {
                continue;
            }
            try (var stream = java.nio.file.Files.list(dir)) {
                stream.filter(java.nio.file.Files::isDirectory)
                        .sorted()
                        .forEach(child -> {
                            String name = child.getFileName().toString();
                            if (java.nio.file.Files.isRegularFile(child.resolve(name + ".mdo"))) {
                                out.add(pair[1] + "." + name);
                            }
                        });
            } catch (java.io.IOException ignored) {
                // best-effort discovery
            }
        }
    }

    /** Current workspace jobs, including unavailable-state reasons; never starts work. */
    public java.util.Map<String, Object> backgroundJobs() { return ProjectProgress.backgroundJobs(); }

    boolean modelsReady(String projectName) {
        List<IProject> selected = selectProjects(projectName);
        if (selected.isEmpty()) {
            return false;
        }
        IBmModelManager mm = awaitBmModelManager();
        IDerivedDataManagerProvider provider =
                FormWriteGateway.coreService(IDerivedDataManagerProvider.class);
        for (IProject p : selected) {
            boolean dtProject = false;
            try {
                for (String nat : p.getDescription().getNatureIds()) {
                    if (nat.contains("com._1c.g5.v8.dt") || nat.toLowerCase().contains("dtproject")) {
                        dtProject = true;
                        break;
                    }
                }
            } catch (CoreException ignored) {
                // description unavailable
            }
            try {
                var model = mm == null ? null : mm.getModel(p);
                if (!dtProject && model != null) {
                    dtProject = true;
                }
                if (!dtProject) {
                    continue;
                }
                if (model == null || model.isDisposed()) {
                    return false;
                }
                if (mm.isLocked(p)) {
                    return false;
                }
                IDerivedDataManager derived = provider == null ? null : provider.get(p);
                if (derived == null || !derived.isAllComputed()) {
                    return false;
                }
            } catch (RuntimeException | LinkageError ignored) {
                return false;
            }
        }
        return true;
    }

    /** Outcome of {@link #cleanProject}. */
    public static final class CleanProjectResult {
        public boolean attempted;
        public boolean stateMayHaveChanged;
        public boolean canceled;
        public boolean monitorCanceled;
        public boolean threadInterrupted;
        public String stage;
        public String cancelCause;
        public String failureType;
        public String failureOrigin;
        public String nextStep;
        public List<String> completedStages = new ArrayList<>();
        public StatusDiagnostic status;
        public List<JobDiagnostic> jobs = new ArrayList<>();
        public boolean jobsTruncated;
        public boolean ok;
        public boolean applied;
        public String name;
        public boolean exists;
        public boolean open;
        public boolean rebuild;
        public boolean autoBuilding;
        public boolean modelReady;
        public int problemsBefore = -1;
        public int problemsAfter = -1;
        public boolean validationCompleted;
        public boolean settled;
        /** Whether the requested build's derived-data pipeline completed. */
        public boolean sawValidation;
        public long elapsedMs;
        public String plan;
        public String warning;
        public String message;
    }

    public static final class StatusDiagnostic {
        public int severity;
        public int code;
        public String plugin;
        public String message;
        public String exception;
        public List<StatusDiagnostic> children = new ArrayList<>();
    }

    public static final class JobDiagnostic {
        public String name;
        public int state;
        public String ruleType;
        public StatusDiagnostic result;
    }

    @FunctionalInterface
    interface CleanWait {
        void await() throws InterruptedException;
    }

    static boolean executeCleanBuild(IProject project, boolean rebuild, IProgressMonitor monitor,
            IJobManager jobs, CleanProjectResult result, CleanWait awaitReady) {
        result.ok = false;
        result.attempted = true;
        try {
            result.stage = "CLEAN_BUILD";
            Jobs.stage("cleaning the project");
            result.stateMayHaveChanged = true;
            project.build(IncrementalProjectBuilder.CLEAN_BUILD, monitor);
            result.applied = true;
            result.completedStages.add(result.stage);
            // A job cancelled after this point leaves the project cleaned and not yet rebuilt.
            if (Jobs.inJob()) {
                Jobs.applied("the build results of " + project.getName() + " are discarded (clean)");
            }
            result.stage = "WAIT_AFTER_CLEAN";
            Jobs.stage("waiting for project services and build jobs after cleaning");
            awaitReady.await();
            result.completedStages.add(result.stage);
            if (rebuild) {
                result.stage = "FULL_BUILD";
                Jobs.stage("rebuilding the project");
                project.build(IncrementalProjectBuilder.FULL_BUILD, monitor);
                result.completedStages.add(result.stage);
                result.stage = "WAIT_AFTER_REBUILD";
                Jobs.stage("waiting for project services and build jobs after rebuilding");
                awaitReady.await();
                result.completedStages.add(result.stage);
            }
            return true;
        } catch (CoreException | InterruptedException | RuntimeException | LinkageError e) {
            if (e instanceof InterruptedException) Thread.currentThread().interrupt();
            recordCleanFailure(result, e, monitor, jobs);
            return false;
        }
    }

    static void waitForCleanServices(BooleanSupplier ready, IProgressMonitor monitor, long deadline)
            throws InterruptedException {
        for (;;) {
            if (Thread.currentThread().isInterrupted()) throw new InterruptedException("Project service wait interrupted");
            if (monitor.isCanceled()) throw new OperationCanceledException();
            if (ready.getAsBoolean()) return;
            long remaining = deadline - System.nanoTime();
            if (remaining <= 0) {
                throw new IllegalStateException("Timed out waiting for project services and build jobs");
            }
            TimeUnit.NANOSECONDS.sleep(Math.min(remaining, TimeUnit.MILLISECONDS.toNanos(200)));
        }
    }

    private boolean cleanServicesReady(IProject project, IJobManager jobs, boolean autoBuilding, boolean edtProject) {
        // EDT records a restart in a queue before scheduling the job that stops its services.
        // The orchestrator may still report the old context as started during that interval.
        var projects = FormWriteGateway.coreService(IDtProjectManager.class);
        var bootstrap = FormWriteGateway.coreService(IDtProjectResourceLifecycleBootstrap.class);
        var orchestrator = FormWriteGateway.coreService(IWorkspaceOrchestrator.class);
        var dtProject = projects == null ? null : projects.getDtProject(project);
        if (edtProject && (orchestrator != null && !orchestrator.isStarted(project)
                || dtProject != null && bootstrap != null && bootstrap.isDtProjectScheduledToRestart(dtProject))) {
            return false;
        }
        return Arrays.stream(jobs.find(ServiceLifecycleJob.FAMILY)).noneMatch(ProjectRestartJob.class::isInstance)
                && jobs.find(ResourcesPlugin.FAMILY_MANUAL_BUILD).length == 0
                && (!autoBuilding || jobs.find(ResourcesPlugin.FAMILY_AUTO_BUILD).length == 0)
                && project.isOpen();
    }

    private static void recordCleanFailure(CleanProjectResult result, Throwable failure,
            IProgressMonitor monitor, IJobManager jobs) {
        result.ok = false;
        result.settled = false;
        result.monitorCanceled = monitor.isCanceled();
        result.threadInterrupted = Thread.currentThread().isInterrupted();
        result.canceled = result.monitorCanceled || result.threadInterrupted;
        Throwable current = failure;
        Throwable origin = failure;
        for (int i = 0; i < 6 && current != null; i++) {
            origin = current;
            result.canceled |= current instanceof OperationCanceledException || current instanceof InterruptedException;
            if (current instanceof CoreException) {
                IStatus status = ((CoreException) current).getStatus();
                if (result.status == null) result.status = statusDiagnostic(status, 0);
                result.canceled |= status != null && status.matches(IStatus.CANCEL);
            }
            if (current == current.getCause()) break;
            current = current.getCause();
        }
        if (result.canceled) {
            result.cancelCause = result.threadInterrupted ? "threadInterrupted"
                    : result.monitorCanceled ? "monitorCanceled" : "unknown";
        }
        result.failureType = failure.getClass().getName();
        if (origin.getStackTrace().length > 0) {
            result.failureOrigin = diagnosticText(origin.getStackTrace()[0].toString());
        }
        result.message = "clean failed at " + result.stage + ": " + failureDescription(failure);
        result.nextStep = "Read edt_projects and edt_project_errors without refresh to inspect the current state. "
                + "Investigate cancellation on a separate test project before retrying clean.";
        try {
            Job[] active = jobs.find(null);
            result.jobsTruncated = active.length > 8;
            for (int i = 0; i < Math.min(8, active.length); i++) {
                Job job = active[i];
                JobDiagnostic diagnostic = new JobDiagnostic();
                diagnostic.name = diagnosticText(job.getName());
                diagnostic.state = job.getState();
                diagnostic.ruleType = job.getRule() == null ? null : job.getRule().getClass().getName();
                diagnostic.result = statusDiagnostic(job.getResult(), 0);
                result.jobs.add(diagnostic);
            }
        } catch (RuntimeException | LinkageError ignored) {
            // Diagnostic collection must not replace the original failure.
        }
    }

    private static StatusDiagnostic statusDiagnostic(IStatus status, int depth) {
        if (status == null) return null;
        StatusDiagnostic result = new StatusDiagnostic();
        result.severity = status.getSeverity();
        result.code = status.getCode();
        result.plugin = diagnosticText(status.getPlugin());
        result.message = diagnosticText(status.getMessage());
        result.exception = status.getException() == null ? null : failureDescription(status.getException());
        if (depth < 1) {
            IStatus[] children = status.getChildren();
            for (int i = 0; i < Math.min(4, children.length); i++) {
                result.children.add(statusDiagnostic(children[i], depth + 1));
            }
        }
        return result;
    }

    private static String failureDescription(Throwable failure) {
        StringBuilder result = new StringBuilder();
        Throwable current = failure;
        for (int i = 0; i < 4 && current != null; i++) {
            if (i > 0) result.append(" <- ");
            result.append(current.getClass().getSimpleName());
            if (current.getMessage() != null) result.append(": ").append(diagnosticText(current.getMessage()));
            if (current == current.getCause()) break;
            current = current.getCause();
        }
        return diagnosticText(result.toString());
    }

    private static String diagnosticText(String value) {
        if (value == null) return null;
        String safe = value.replaceAll("(?i)\\b(Bearer|Basic)\\s+[A-Za-z0-9._~+/-]+=*", "$1 <redacted>")
                .replaceAll("(?i)([\"']?)\\b(password|passwd|pwd|token|secret|authorization|proxyPassword)\\1"
                + "\\s*[:=]\\s*(?:\"(?:\\\\.|[^\"\\\\])*\"|'(?:\\\\.|[^'\\\\])*'|[^\\r\\n,;\\]\\)\\}]+)",
                        "$2=<redacted>")
                .replaceAll("[\\r\\n\\t]+", " ");
        return safe.length() > 400 ? safe.substring(0, 400) + "..." : safe;
    }

    /**
     * Discard a project's build results and let them be recomputed - the programmatic equivalent of
     * EDT's "Clean" dialog. EDT hangs its checks off the build, so this is what makes validation run
     * again: a marker can otherwise survive long after the code that caused it was fixed, and reading
     * a stale marker is worse than reading none.
     *
     * <p>After building, marker counts are polled until they stop changing, so the caller gets numbers
     * that have settled rather than a snapshot taken mid-validation.
     *
     * @param projectName  project to clean
     * @param rebuild      also run a full build afterwards (what the Clean dialog does when auto-build
     *                     is off); {@code false} cleans only
     * @param waitSeconds  time budget for waiting for project services, build jobs and validation
     * @param apply        {@code false} reports the plan and the current problem count; {@code true}
     *                     performs the clean
     */
    public CleanProjectResult cleanProject(String projectName, boolean rebuild, int waitSeconds,
            boolean apply) {
        CleanProjectResult r = new CleanProjectResult();
        r.stage = "PREFLIGHT";
        r.name = projectName;
        r.rebuild = rebuild;
        if (projectName == null || projectName.isBlank()) {
            r.message = "projectName is required";
            return r;
        }
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        r.exists = p.exists();
        r.open = r.exists && p.isOpen();
        if (!r.exists) {
            r.message = "project not found in the workspace: " + projectName;
            return r;
        }
        if (!r.open) {
            r.message = "project is closed: " + projectName;
            return r;
        }
        r.autoBuilding = ResourcesPlugin.getWorkspace().isAutoBuilding();
        IProgressMonitor monitor = JobProgressMonitor.create();
        IJobManager jobs = Job.getJobManager();
        long started = System.currentTimeMillis();
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(waitSeconds > 0 ? waitSeconds : 120);
        boolean edtProject = listProjectsDetailed().stream().anyMatch(pi -> projectName.equals(pi.name) && pi.dtProject);
        BooleanSupplier ready = () -> cleanServicesReady(p, jobs, r.autoBuilding, edtProject);
        if (apply) {
            r.stage = "WAIT_BEFORE_CLEAN";
            Jobs.stage("waiting for project services before cleaning");
            try {
                waitForCleanServices(() -> ready.getAsBoolean() && modelsReady(projectName), monitor, deadline);
                r.completedStages.add(r.stage);
            } catch (InterruptedException | RuntimeException | LinkageError failure) {
                if (failure instanceof InterruptedException) Thread.currentThread().interrupt();
                recordCleanFailure(r, failure, monitor, jobs);
                r.elapsedMs = System.currentTimeMillis() - started;
                return r;
            }
        }
        r.modelReady = modelsReady(projectName);
        r.problemsBefore = countProblems(projectName);
        if (!r.modelReady) {
            r.message = "The project model or derived data is not ready. Inspect edt_projects.";
            return r;
        }
        r.ok = true;
        r.stage = "PLANNED";
        r.plan = "Clean project \"" + projectName + "\""
                + (rebuild ? " and run a full build" : "")
                + " (auto-build is " + (r.autoBuilding ? "on" : "off")
                + "; " + r.problemsBefore + " problem(s) reported now)";
        if (!rebuild && !r.autoBuilding) {
            r.warning = "auto-build is off and rebuild=false - the project would be left unbuilt, so "
                    + "validation would report nothing at all. Pass rebuild=true.";
        }
        if (!apply) {
            return r;
        }

        if (!executeCleanBuild(p, rebuild, monitor, jobs, r, () -> waitForCleanServices(ready, monitor, deadline))) {
            if (r.stateMayHaveChanged) {
                r.problemsAfter = countProblems(projectName);
                r.modelReady = modelsReady(projectName);
            }
            r.elapsedMs = System.currentTimeMillis() - started;
            return r;
        }

        // Builds and service restarts can finish before EDT's derived computations. Read their
        // manager from the reopened project only after the previous wait has established readiness.
        r.stage = "VALIDATION_WAIT";
        Jobs.stage("waiting for background validation");
        ValidationSettle settle = new ValidationSettle();
        try {
            IDerivedDataManagerProvider provider =
                    FormWriteGateway.coreService(IDerivedDataManagerProvider.class);
            IDerivedDataManager derived = provider == null ? null : provider.get(p);
            long limit = TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime());
            r.validationCompleted = (rebuild || r.autoBuilding) && derived != null && limit > 0
                    && derived.waitAllComputations(limit) && derived.isAllComputed();
            r.settled = r.validationCompleted && awaitSettle(projectName, settle,
                    Math.max(0L, TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime())),
                    2000L, ready);
            if (Thread.currentThread().isInterrupted()) {
                throw new InterruptedException("Validation wait interrupted");
            }
            if (monitor.isCanceled()) throw new OperationCanceledException();
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            recordCleanFailure(r, interrupted, monitor, jobs);
            r.elapsedMs = System.currentTimeMillis() - started;
            return r;
        } catch (RuntimeException | LinkageError failure) {
            recordCleanFailure(r, failure, monitor, jobs);
            r.elapsedMs = System.currentTimeMillis() - started;
            return r;
        }
        r.sawValidation = r.validationCompleted;
        r.problemsAfter = r.settled ? settle.problems() : countProblems(projectName);
        r.modelReady = modelsReady(projectName);
        r.elapsedMs = System.currentTimeMillis() - started;
        r.ok = true;
        r.stage = r.settled ? "COMPLETE" : "VALIDATION_WAIT";
        if (!r.settled) {
            r.warning = appendHint(r.warning, "Validation completion or a stable problem count was not established.");
            r.nextStep = "Read edt_projects and edt_project_errors without refresh before deciding whether to retry.";
        }
        r.message = "cleaned " + projectName + (rebuild ? " and rebuilt" : "")
                + "; problems " + r.problemsBefore + " -> " + r.problemsAfter
                + (r.settled
                        ? (r.sawValidation ? " (settled)"
                                : " (settled, but validation was never seen running - if the count "
                                        + "looks too good, re-read edt_project_errors in a moment)")
                        : " - validation completion or a stable problem count was not established; "
                                + "read edt_project_errors without refresh");
        return r;
    }

    /** Lightweight problem count for polling without allocating Problem DTOs or extraInfo maps. */
    private int countProblems(String projectName) {
        try {
            List<IProject> projects = selectProjects(projectName);
            int total = 0;
            IMarkerManager mgr = null;
            try {
                mgr = ServiceAccess.get(IMarkerManager.class);
            } catch (RuntimeException | LinkageError ignored) {
                // headless CLI without EDT marker store - count Eclipse markers only
            }
            for (IProject p : projects) {
                IMarker[] markers = p.findMarkers(IMarker.PROBLEM, true, IResource.DEPTH_INFINITE);
                for (IMarker m : markers) {
                    int sev = m.getAttribute(IMarker.SEVERITY, IMarker.SEVERITY_INFO);
                    if (sev == IMarker.SEVERITY_ERROR || sev == IMarker.SEVERITY_WARNING) {
                        total++;
                    }
                }
                if (mgr != null) {
                    int[] edtCount = {0};
                    try {
                        mgr.markers(MarkerFilter.createProjectFilter(p)).forEach(mk -> {
                            MarkerSeverity ms = mk.getSeverity();
                            if (ms != null && ms != MarkerSeverity.NONE) {
                                edtCount[0]++;
                            }
                        });
                    } catch (RuntimeException | LinkageError ignored) {
                        // ignore EDT marker store errors
                    }
                    total += edtCount[0];
                }
            }
            return total;
        } catch (CoreException | RuntimeException e) {
            return -1;
        }
    }

    /** Outcome of {@link #deleteProject}. */
    public static final class DeleteProjectResult {
        public boolean ok;
        public boolean applied;
        public String name;
        public boolean exists;
        public boolean open;
        public boolean contentOnDisk;
        public boolean deleteContent;
        public String location;
        public int fileCount = -1;
        public String plan;
        public String warning;
        public String message;
    }

    /**
     * Remove a project from the workspace, completing the create/work/delete cycle that
     * {@code edt_create_extension} and {@code edt_create_external_object} start.
     *
     * <p>Deletion goes through the Eclipse workspace rather than the file system on purpose: the
     * workspace updates its own resource tree, so the project does not come back from the tree
     * snapshot on the next start. Removing a project's folder by hand leaves exactly that ghost -
     * a registered, contentless project whose name stays taken.
     *
     * <p>Destructive, so it follows the same rule as the other breaking tools: dry-run by default and
     * {@code force} required for the actual delete.
     *
     * @param projectName   project to remove
     * @param deleteContent also erase its files from disk; {@code false} unregisters and leaves them
     * @param force         explicit override, required for {@code apply}
     * @param apply         {@code false} reports the plan; {@code true} performs the delete
     */
    public DeleteProjectResult deleteProject(String projectName, boolean deleteContent, boolean force,
            boolean apply) {
        DeleteProjectResult r = new DeleteProjectResult();
        r.name = projectName;
        r.deleteContent = deleteContent;
        if (projectName == null || projectName.isBlank()) {
            r.message = "projectName is required";
            return r;
        }
        IProject p = ResourcesPlugin.getWorkspace().getRoot().getProject(projectName);
        r.exists = p.exists();
        if (!r.exists) {
            r.message = "project not found in the workspace: " + projectName;
            return r;
        }
        r.open = p.isOpen();
        java.io.File dir = (p.getLocation() == null) ? null : p.getLocation().toFile();
        r.location = (dir == null) ? null : dir.toString();
        r.contentOnDisk = dir != null && dir.isDirectory();
        if (r.contentOnDisk) {
            r.fileCount = countFiles(dir);
        }
        r.ok = true;
        r.plan = "Remove project \"" + projectName + "\" from the workspace"
                + (deleteContent
                        ? " AND delete its files from disk"
                                + (r.fileCount >= 0 ? " (" + r.fileCount + " file(s))" : "")
                        : " (files on disk are kept)")
                + (r.location != null ? " [" + r.location + "]" : "");
        if (!r.contentOnDisk) {
            r.warning = "the project is registered but has no folder on disk - a ghost left by a manual "
                    + "folder removal; deleting it here frees the name.";
        } else if (deleteContent) {
            r.warning = "deleting the content is irreversible - the files are erased, not moved to trash.";
        }

        if (!apply) {
            return r;
        }
        if (!force) {
            r.message = "deleting a project is irreversible - apply refused; pass force=true to perform it.";
            return r;
        }
        try {
            // force=true: delete even when the workspace is out of sync with disk, which is exactly
            // the ghost case (registered project, missing folder).
            p.delete(deleteContent, true, new org.eclipse.core.runtime.NullProgressMonitor());
            // Persist the removal right away. The workspace keeps its resource tree in memory and only
            // snapshots it periodically, so an EDT that is stopped hard before the next snapshot would
            // replay the older tree on startup - and the project would come back as a ghost, which is
            // exactly what this tool exists to avoid.
            String persisted = snapshotWorkspace();
            r.applied = true;
            r.message = "removed project " + projectName
                    + (deleteContent ? " and deleted its files" : " (files kept on disk)")
                    + (persisted == null ? "" : " - WARNING: " + persisted);
        } catch (CoreException e) {
            r.applied = false;
            r.message = "delete failed: " + GatewaySupport.describeCause(e);
        }
        return r;
    }

    /** Outcome of registering or creating a project in the workspace. */
    public static final class ImportProjectResult {
        public boolean ok;
        public boolean applied;
        public String name;
        public String declaredName;
        public String location;
        public boolean directory;
        public boolean descriptor;
        public boolean already;
        public boolean nameTaken;
        public boolean insideWorkspace;
        public boolean open;
        public String mode;
        public String sourcePath;
        public String sourceKind;
        public String version;
        public String plan;
        public String warning;
        public String message;
    }

    /**
     * Register an existing project directory in the workspace - "Import existing project" without the
     * dialog, the one step of the create/work/delete cycle that had no programmatic form.
     *
     * <p>Why it is needed: an extension in "modification and control" mode is validated against a BASE
     * project that must sit on the target release. The checkout at hand is usually on some other
     * branch, so the second project comes from a worktree - and adding it was a GUI-only action, which
     * stopped the work dead.
     *
     * <p>The name comes from the directory's own {@code .project} unless the caller overrides it: two
     * checkouts of one repository declare the SAME name, and the workspace allows a name once, so the
     * override is what makes the second one importable at all.
     *
     * @param path      directory holding a {@code .project} file
     * @param name      name to register it under; {@code null} keeps the declared one
     * @param apply     {@code false} reports the plan; {@code true} registers and opens the project
     */
    static void reuseExistingProject(IProject project, ImportProjectResult result, boolean apply) {
        result.name = project.getName();
        if (!project.exists()) {
            result.message = "the registered project no longer exists: " + result.name;
            return;
        }
        result.already = true;
        result.open = project.isOpen();
        result.ok = true;
        result.plan = result.open ? "Keep existing open project " + result.name : "Open existing project " + result.name;
        if (result.open || !apply) return;
        try {
            project.open(new NullProgressMonitor());
            result.open = project.isOpen();
            result.ok = result.open;
            result.applied = result.open;
            result.message = result.open ? "opened existing project without reimport: " + result.name
                    : "EDT did not open the existing project: " + result.name;
        } catch (CoreException | RuntimeException failure) {
            result.ok = false;
            result.message = "could not open the existing project: " + GatewaySupport.describeCause(failure);
        }
    }

    public ImportProjectResult importProject(String path, String name, String mode, boolean apply) {
        String requested = mode == null ? "" : mode.strip();
        if (requested.isEmpty() || requested.equalsIgnoreCase("existing")) {
            return importProject(path, name, apply);
        }
        if (requested.equalsIgnoreCase("configuration")) {
            return new ConfigurationImportGateway().importConfiguration(path, name, apply);
        }
        ImportProjectResult result = new ImportProjectResult();
        result.message = "mode must be existing or configuration";
        return result;
    }

    public ImportProjectResult importProject(String path, String name, boolean apply) {
        ImportProjectResult r = new ImportProjectResult();
        r.location = path;
        if (path == null || path.isBlank()) {
            r.message = "path is required (the directory holding the project)";
            return r;
        }
        java.nio.file.Path dir;
        try {
            dir = java.nio.file.Path.of(path).toAbsolutePath().normalize();
        } catch (RuntimeException badPath) {
            r.message = "path is not a valid file path: " + path;
            return r;
        }
        r.location = dir.toString();
        r.directory = java.nio.file.Files.isDirectory(dir);
        if (!r.directory) {
            r.message = "not a directory: " + r.location;
            return r;
        }
        java.nio.file.Path descriptorFile = dir.resolve(".project");
        r.descriptor = java.nio.file.Files.isRegularFile(descriptorFile);
        if (!r.descriptor) {
            r.message = "no .project file in " + r.location
                    + " - an existing project is imported by its descriptor; this directory holds none.";
            return r;
        }
        org.eclipse.core.resources.IProjectDescription description;
        try {
            description = ResourcesPlugin.getWorkspace().loadProjectDescription(
                    new org.eclipse.core.runtime.Path(descriptorFile.toString()));
        } catch (CoreException | RuntimeException e) {
            r.message = "the .project file could not be read: " + GatewaySupport.describeCause(e);
            return r;
        }
        r.declaredName = description.getName();
        r.name = (name != null && !name.isBlank()) ? name.trim() : r.declaredName;
        if (r.name == null || r.name.isBlank()) {
            r.message = "the .project file declares no name - pass name explicitly";
            return r;
        }
        description.setName(r.name);
        // A directory that already lies inside the workspace root is registered by name alone: setting
        // an explicit location for it is what Eclipse rejects as "overlaps the workspace location".
        java.nio.file.Path workspaceRoot = ResourcesPlugin.getWorkspace().getRoot().getLocation() == null
                ? null
                : java.nio.file.Path.of(
                        ResourcesPlugin.getWorkspace().getRoot().getLocation().toOSString());
        r.insideWorkspace = workspaceRoot != null && dir.getParent() != null
                && dir.getParent().equals(workspaceRoot);
        if (!r.insideWorkspace) {
            description.setLocation(new org.eclipse.core.runtime.Path(dir.toString()));
        }

        IProject existing = ResourcesPlugin.getWorkspace().getRoot().getProject(r.name);
        if (existing.exists()) {
            java.io.File where = (existing.getLocation() == null) ? null : existing.getLocation().toFile();
            if (where != null && where.toPath().toAbsolutePath().normalize().equals(dir)) {
                reuseExistingProject(existing, r, apply);
                return r;
            }
            r.nameTaken = true;
            r.message = "the workspace already has a project named \"" + r.name + "\""
                    + (where == null ? "" : " at " + where)
                    + " - pass another name to import this directory beside it.";
            return r;
        }

        r.ok = true;
        r.plan = "Register " + r.location + " as project \"" + r.name + "\""
                + (r.name.equals(r.declaredName) ? "" : " (its .project declares \"" + r.declaredName + "\")")
                + " and open it";
        if (!r.name.equals(r.declaredName)) {
            r.warning = "the project is registered under a name of its own while the .project on disk "
                    + "keeps the declared one - that is how two checkouts of one repository live side "
                    + "by side, and nothing on disk is rewritten.";
        }
        if (!apply) {
            return r;
        }
        try {
            org.eclipse.core.runtime.IProgressMonitor monitor = JobProgressMonitor.create();
            existing.create(description, monitor);
            existing.open(monitor);
            r.open = existing.isOpen();
            r.applied = true;
            String persisted = snapshotWorkspace();
            r.message = "imported " + r.location + " as \"" + r.name + "\""
                    + " - validation of a freshly imported project takes a while; read"
                    + " edt_project_errors after edt_clean_project rather than right away"
                    + (persisted == null ? "" : " - WARNING: " + persisted);
        } catch (CoreException | RuntimeException e) {
            r.ok = false;
            r.message = "import failed: " + GatewaySupport.describeCause(e);
        }
        return r;
    }

    /**
     * Snapshot the workspace so structural changes survive a hard stop. Returns {@code null} on
     * success, otherwise a short reason worth reporting alongside an otherwise successful delete.
     */
    static String snapshotWorkspace() {
        try {
            ResourcesPlugin.getWorkspace().save(false, new org.eclipse.core.runtime.NullProgressMonitor());
            return null;
        } catch (CoreException | RuntimeException e) {
            return "the workspace could not be snapshotted (" + GatewaySupport.describeCause(e)
                    + "). The change may be lost if EDT stops before the next snapshot.";
        }
    }

    /** Files under a directory, counted recursively; -1 when it cannot be walked. */
    private static int countFiles(java.io.File dir) {
        java.io.File[] children = dir.listFiles();
        if (children == null) {
            return -1;
        }
        int total = 0;
        for (java.io.File child : children) {
            if (child.isDirectory()) {
                int nested = countFiles(child);
                if (nested > 0) {
                    total += nested;
                }
            } else {
                total++;
            }
        }
        return total;
    }
}
