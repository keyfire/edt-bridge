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

import java.util.concurrent.TimeUnit;
import java.util.function.LongSupplier;
import java.util.function.Supplier;

/**
 * Bounded wait for an OSGi service that may still be registering during headless EDT cold start.
 *
 * <p>Equinox DS activates {@code McpServerComponent} and opens the HTTP port before EDT finishes
 * registering core services such as {@code IBmModelManager}. Polling briefly with a hard bound
 * lets early tool calls succeed seamlessly once the service appears, and otherwise produces a
 * clear, retryable diagnostic instead of a raw {@code ServiceUnavailableException}.
 */
public final class ServiceWait {

    private ServiceWait() {
    }

    /** Injectable sleep seam so unit tests exercise timeouts without real wall-clock delays. */
    @FunctionalInterface
    public interface Sleeper {
        void sleepMillis(long millis) throws InterruptedException;
    }

    /**
     * Poll {@code lookup} until it returns a non-null service or {@code timeoutMillis} elapses.
     * {@link RuntimeException} and {@link LinkageError} are treated as transient absence while
     * Equinox DS is still wiring services.
     */
    public static <T> T await(Supplier<T> lookup, long timeoutMillis, long pollMillis)
            throws InterruptedException {
        return await(lookup, timeoutMillis, pollMillis, System::nanoTime, Thread::sleep);
    }

    public static <T> T await(Supplier<T> lookup, long timeoutMillis, long pollMillis,
            LongSupplier clockNanos, Sleeper sleeper) throws InterruptedException {
        T immediate = tryGet(lookup);
        if (immediate != null || timeoutMillis <= 0L) {
            return immediate;
        }
        long stepMs = Math.max(1L, pollMillis);
        long deadline = clockNanos.getAsLong() + TimeUnit.MILLISECONDS.toNanos(timeoutMillis);
        while (true) {
            if (Thread.currentThread().isInterrupted()) {
                throw new InterruptedException("Interrupted while waiting for EDT core services");
            }
            long remainingNanos = deadline - clockNanos.getAsLong();
            if (remainingNanos <= 0L) {
                return tryGet(lookup);
            }
            long remainingMs = TimeUnit.NANOSECONDS.toMillis(remainingNanos);
            long waitMs = Math.min(stepMs, Math.max(1L, remainingMs));
            sleeper.sleepMillis(waitMs);
            T service = tryGet(lookup);
            if (service != null) {
                return service;
            }
        }
    }

    /** Non-blocking probe: returns the service, or {@code null} if unavailable or not registered. */
    public static <T> T tryGet(Supplier<T> lookup) {
        try {
            return lookup.get();
        } catch (RuntimeException | LinkageError unavailable) {
            return null;
        }
    }

    /** Actionable, retryable message when core EDT services are not registered yet. */
    public static String unavailableMessage(String serviceName, long waitedMillis) {
        String base = "EDT core services (" + serviceName + ") are not registered yet";
        if (waitedMillis > 0L) {
            base += " after waiting " + waitedMillis + " ms";
        }
        return base + " - EDT is still starting; retry in a few seconds or wait until /status reports servicesReady=true.";
    }
}
