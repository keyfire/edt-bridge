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
package io.github.keyfire.edtbridge.core;

import java.io.IOException;
import java.nio.file.AccessDeniedException;
import java.nio.file.FileVisitResult;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.SimpleFileVisitor;
import java.nio.file.attribute.BasicFileAttributes;
import java.nio.file.attribute.PosixFilePermission;
import java.nio.file.attribute.PosixFilePermissions;
import java.nio.file.attribute.UserPrincipal;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * Pure filesystem probe for files or directories that exist on disk under a project tree but
 * cannot be read by the EDT process (e.g. a file created with mode 0600 by another UID).
 *
 * <p>Eclipse/EDT can silently skip unreadable files during validation and report zero errors,
 * hiding the failure until a downstream export or build step hits Permission denied.
 */
public final class UnreadableFiles {

    private static final Set<String> SKIP_DIRS = Set.of(
            ".git", ".svn", ".hg", ".settings", ".metadata", "bin", "build", "target", "node_modules");

    public static final int DEFAULT_LIMIT = 100;

    private UnreadableFiles() {
    }

    public record Entry(
            String relativePath,
            String absolutePath,
            String owner,
            String permissions,
            String reason) {
    }

    /** Scan {@code scanRoot} (usually {@code projectRoot/src}) for files/folders unreadable by this process. */
    public static List<Entry> scan(Path projectRoot, Path scanRoot, String pathPrefix,
            List<String> nameTokens) {
        return scan(projectRoot, scanRoot, pathPrefix, nameTokens, DEFAULT_LIMIT);
    }

    public static List<Entry> scan(Path projectRoot, Path scanRoot, String pathPrefix,
            List<String> nameTokens, int limit) {
        List<Entry> found = new ArrayList<>();
        if (projectRoot == null || scanRoot == null || !Files.exists(scanRoot)) {
            return found;
        }
        int cap = limit > 0 ? limit : DEFAULT_LIMIT;
        boolean filter = pathPrefix != null || (nameTokens != null && !nameTokens.isEmpty());
        if (!Files.isReadable(scanRoot)) {
            Entry e = buildEntry(projectRoot, scanRoot, "directory or file is not readable");
            if (!filter || ProblemFilter.matchesLocation(e.relativePath(), pathPrefix, nameTokens)) {
                found.add(e);
            }
            return found;
        }
        try {
            Files.walkFileTree(scanRoot, new SimpleFileVisitor<>() {
                @Override
                public FileVisitResult preVisitDirectory(Path dir, BasicFileAttributes attrs) {
                    if (found.size() >= cap) {
                        return FileVisitResult.TERMINATE;
                    }
                    if (!dir.equals(scanRoot)) {
                        Path name = dir.getFileName();
                        if (name != null && SKIP_DIRS.contains(name.toString())) {
                            return FileVisitResult.SKIP_SUBTREE;
                        }
                    }
                    if (!Files.isReadable(dir)) {
                        record(dir, "directory is not readable");
                        return FileVisitResult.SKIP_SUBTREE;
                    }
                    return FileVisitResult.CONTINUE;
                }

                @Override
                public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) {
                    if (found.size() >= cap) {
                        return FileVisitResult.TERMINATE;
                    }
                    if (Files.exists(file) && !Files.isReadable(file)) {
                        record(file, "file is not readable");
                    }
                    return found.size() >= cap ? FileVisitResult.TERMINATE : FileVisitResult.CONTINUE;
                }

                @Override
                public FileVisitResult visitFileFailed(Path file, IOException exc) {
                    if (found.size() >= cap) {
                        return FileVisitResult.TERMINATE;
                    }
                    if (exc instanceof AccessDeniedException || (Files.exists(file) && !Files.isReadable(file))) {
                        record(file, exc != null && exc.getMessage() != null ? exc.getMessage() : "access denied");
                    }
                    return found.size() >= cap ? FileVisitResult.TERMINATE : FileVisitResult.CONTINUE;
                }

                private void record(Path target, String reason) {
                    Entry entry = buildEntry(projectRoot, target, reason);
                    if (!filter || ProblemFilter.matchesLocation(entry.relativePath(), pathPrefix, nameTokens)) {
                        found.add(entry);
                    }
                }
            });
        } catch (IOException ignored) {
            // Best-effort scan; never fail the caller's validation report because of a transient walk error.
        }
        return found;
    }

    /** Inspect a single file on disk; returns an {@link Entry} if it exists and is unreadable, else {@code null}. */
    public static Entry inspectFile(Path file, String relativePath) {
        if (file == null || !Files.exists(file)) {
            return null;
        }
        if (!Files.isReadable(file)) {
            return buildEntryWithRelative(relativePath != null ? relativePath : file.toString(),
                    file, "file is not readable");
        }
        return null;
    }

    /** True when a caught exception chain indicates an OS permission error (AccessDeniedException / Permission denied). */
    public static boolean isPermissionFailure(Throwable failure) {
        Throwable cur = failure;
        int depth = 0;
        while (cur != null && depth++ < 16) {
            if (cur instanceof AccessDeniedException) {
                return true;
            }
            String msg = cur.getMessage();
            if (msg != null) {
                String lower = msg.toLowerCase(java.util.Locale.ROOT);
                if (lower.contains("permission denied") || lower.contains("access is denied")) {
                    return true;
                }
            }
            cur = cur.getCause();
        }
        return false;
    }

    /** Build an Entry after a read failed with a permission error (covers Windows ACLs where isReadable may return true). */
    public static Entry inspectAfterFailure(Path file, String relativePath, Throwable failure) {
        Entry direct = inspectFile(file, relativePath);
        if (direct != null) {
            return direct;
        }
        if (file != null && Files.exists(file) && isPermissionFailure(failure)) {
            return buildEntryWithRelative(relativePath != null ? relativePath : file.toString(),
                    file, failure != null && failure.getMessage() != null ? failure.getMessage() : "permission denied");
        }
        return null;
    }

    /** Human-readable error message for diagnostics and tool errors. */
    public static String describe(Entry entry) {
        if (entry == null) {
            return "File is not readable by EDT process (Permission denied)";
        }
        StringBuilder sb = new StringBuilder();
        sb.append("File is not readable by EDT process (Permission denied): ")
                .append(entry.relativePath());
        List<String> meta = new ArrayList<>();
        if (entry.owner() != null && !entry.owner().isBlank()) {
            meta.add("owner=" + entry.owner());
        }
        if (entry.permissions() != null && !entry.permissions().isBlank()) {
            meta.add("permissions=" + entry.permissions());
        }
        if (!meta.isEmpty()) {
            sb.append(" [").append(String.join(", ", meta)).append("]");
        }
        return sb.toString();
    }

    private static Entry buildEntry(Path projectRoot, Path target, String reason) {
        String rel;
        try {
            rel = projectRoot.relativize(target).toString().replace('\\', '/');
        } catch (IllegalArgumentException ignored) {
            rel = target.toString().replace('\\', '/');
        }
        return buildEntryWithRelative(rel, target, reason);
    }

    private static Entry buildEntryWithRelative(String relativePath, Path target, String reason) {
        String owner = null;
        try {
            UserPrincipal principal = Files.getOwner(target);
            if (principal != null) {
                owner = principal.getName();
            }
        } catch (IOException | UnsupportedOperationException | SecurityException ignored) {
        }
        String perms = null;
        try {
            Set<PosixFilePermission> posix = Files.getPosixFilePermissions(target);
            perms = PosixFilePermissions.toString(posix);
        } catch (IOException | UnsupportedOperationException | SecurityException ignored) {
        }
        return new Entry(
                relativePath.replace('\\', '/'),
                target.toAbsolutePath().toString(),
                owner,
                perms,
                reason);
    }
}
