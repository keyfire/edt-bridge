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

import java.util.ArrayList;
import java.util.List;
import java.util.function.BooleanSupplier;
import java.util.function.LongSupplier;

/**
 * Bounded wait for project model readiness on non-refresh {@code edt_project_errors} reads, and
 * single-line diagnostic hints when background validation is still running.
 *
 * <p>Kept in {@code core} without Eclipse/EDT types so timeout, early exit, interruption and hint
 * formatting are tested directly without a live workspace.
 */
public final class ModelReadinessWait {

    public static final long DEFAULT_POLL_INTERVAL_MS = 500L;

    @FunctionalInterface
    public interface Sleeper {
        void sleep(long millis) throws InterruptedException;
    }

    public record Result(int requestedSeconds, long waitedMs, int polls,
            boolean ready, boolean timedOut, boolean interrupted) { }

    private ModelReadinessWait() { }

    public static Result await(BooleanSupplier readyCheck, int waitSeconds) {
        return await(readyCheck, waitSeconds, DEFAULT_POLL_INTERVAL_MS, Thread::sleep, System::currentTimeMillis);
    }

    public static Result await(BooleanSupplier readyCheck, int waitSeconds, long pollIntervalMs,
            Sleeper sleeper, LongSupplier clockMs) {
        int requested = Math.max(0, waitSeconds);
        long started = clockMs.getAsLong();
        if (readyCheck.getAsBoolean()) {
            return new Result(requested, 0L, 1, true, false, false);
        }
        if (requested == 0) {
            return new Result(0, 0L, 1, false, false, false);
        }
        long stepMs = Math.max(1L, pollIntervalMs);
        long deadline = started + requested * 1000L;
        int polls = 1;
        while (true) {
            long now = clockMs.getAsLong();
            long remaining = deadline - now;
            if (remaining <= 0L) {
                return new Result(requested, Math.max(0L, now - started), polls, false, true, false);
            }
            try {
                sleeper.sleep(Math.min(stepMs, remaining));
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                long elapsed = Math.max(0L, clockMs.getAsLong() - started);
                return new Result(requested, elapsed, polls, false, false, true);
            }
            polls++;
            if (readyCheck.getAsBoolean()) {
                long elapsed = Math.max(0L, clockMs.getAsLong() - started);
                return new Result(requested, elapsed, polls, true, false, false);
            }
        }
    }

    /**
     * Single-line diagnostic hint when {@code modelReady=false}. Never contains line breaks so
     * brief text output keeps its one-line {@code hint:} slot.
     */
    public static String notReadyHint(int problemCount, int requestedWaitSeconds, Result waitResult,
            List<String> activeJobs, List<String> pendingStages) {
        StringBuilder sb = new StringBuilder();
        sb.append("The project model or derived data is not ready");
        if (waitResult != null && waitResult.timedOut()) {
            sb.append(" after waiting ").append(waitResult.requestedSeconds()).append("s");
        } else if (waitResult != null && waitResult.interrupted()) {
            sb.append(" (wait interrupted)");
        }
        List<String> cleanJobs = sanitize(activeJobs, 4);
        if (!cleanJobs.isEmpty()) {
            sb.append("; active background job(s): ").append(String.join(", ", cleanJobs));
        }
        List<String> cleanStages = sanitize(pendingStages, 3);
        if (!cleanStages.isEmpty()) {
            sb.append("; pending model state: ").append(String.join(", ", cleanStages));
        }
        sb.append(". Counts are a partial snapshot, not a clean validation result.");
        if (requestedWaitSeconds <= 0) {
            sb.append(" Pass waitSeconds (e.g. 15-60) to wait for validation in one call instead of polling.");
        }
        if (problemCount == 0) {
            sb.append(" Current problemCount is 0; if background validation does not finish, "
                    + "building or exporting the project is still possible.");
        } else {
            sb.append(" Re-read with waitSeconds or check edt_projects.");
        }
        return sb.toString();
    }

    private static List<String> sanitize(List<String> items, int max) {
        List<String> out = new ArrayList<>();
        if (items == null) {
            return out;
        }
        for (String item : items) {
            if (item == null) {
                continue;
            }
            String clean = item.replaceAll("[\\r\\n\\t]+", " ").trim();
            if (!clean.isEmpty() && !out.contains(clean)) {
                out.add(clean);
                if (out.size() >= max) {
                    break;
                }
            }
        }
        return out;
    }
}
