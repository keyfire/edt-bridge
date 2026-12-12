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

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class ModelReadinessWaitTest {

    @Test
    @DisplayName("returns immediately when model is already ready")
    void returnsImmediatelyWhenAlreadyReady() {
        AtomicInteger sleeps = new AtomicInteger();
        ModelReadinessWait.Result res = ModelReadinessWait.await(
                () -> true, 30, 500L, ms -> sleeps.incrementAndGet(), () -> 1000L);
        assertTrue(res.ready());
        assertFalse(res.timedOut());
        assertFalse(res.interrupted());
        assertEquals(1, res.polls());
        assertEquals(0L, res.waitedMs());
        assertEquals(0, sleeps.get());
    }

    @Test
    @DisplayName("waitSeconds=0 returns immediately without sleeping when model is not ready")
    void waitZeroDoesNotSleep() {
        AtomicInteger sleeps = new AtomicInteger();
        ModelReadinessWait.Result res = ModelReadinessWait.await(
                () -> false, 0, 500L, ms -> sleeps.incrementAndGet(), () -> 1000L);
        assertFalse(res.ready());
        assertFalse(res.timedOut());
        assertEquals(1, res.polls());
        assertEquals(0, sleeps.get());
    }

    @Test
    @DisplayName("polls until ready within budget and stops early")
    void pollsUntilReadyWithinBudget() {
        AtomicLong clock = new AtomicLong(10_000L);
        AtomicInteger checks = new AtomicInteger();
        ModelReadinessWait.Result res = ModelReadinessWait.await(
                () -> checks.incrementAndGet() >= 3,
                10,
                500L,
                clock::addAndGet,
                clock::get);
        assertTrue(res.ready());
        assertFalse(res.timedOut());
        assertEquals(3, res.polls());
        assertEquals(1000L, res.waitedMs());
    }

    @Test
    @DisplayName("times out when model stays unready past waitSeconds")
    void timesOutWhenNeverReady() {
        AtomicLong clock = new AtomicLong(5_000L);
        ModelReadinessWait.Result res = ModelReadinessWait.await(
                () -> false,
                2,
                500L,
                clock::addAndGet,
                clock::get);
        assertFalse(res.ready());
        assertTrue(res.timedOut());
        assertFalse(res.interrupted());
        assertEquals(2000L, res.waitedMs());
        assertEquals(5, res.polls());
    }

    @Test
    @DisplayName("interrupted wait preserves interrupt status and reports interrupted")
    void handlesInterruptionGracefully() {
        try {
            ModelReadinessWait.Result res = ModelReadinessWait.await(
                    () -> false,
                    5,
                    500L,
                    ms -> { throw new InterruptedException("stop"); },
                    () -> 1000L);
            assertFalse(res.ready());
            assertFalse(res.timedOut());
            assertTrue(res.interrupted());
            assertTrue(Thread.currentThread().isInterrupted());
        } finally {
            Thread.interrupted(); // clear interrupt flag for other tests
        }
    }

    @Test
    @DisplayName("notReadyHint names active jobs, pending stages and zero-problem build guidance on one line")
    void notReadyHintIncludesDiagnosticsAndZeroProblemGuidance() {
        String noWait = ModelReadinessWait.notReadyHint(
                0,
                0,
                null,
                List.of("Extended object validation (RUNNING)"),
                List.of("Ext78: AFTER_BUILD/WAITING_STAGE_PROCCESING_END"));
        assertFalse(noWait.contains("\n"), noWait);
        assertTrue(noWait.contains("Extended object validation (RUNNING)"), noWait);
        assertTrue(noWait.contains("AFTER_BUILD/WAITING_STAGE_PROCCESING_END"), noWait);
        assertTrue(noWait.contains("waitSeconds"), noWait);
        assertTrue(noWait.contains("problemCount is 0"), noWait);
        assertTrue(noWait.contains("building or exporting"), noWait);

        ModelReadinessWait.Result timedOut = new ModelReadinessWait.Result(30, 30_000L, 61, false, true, false);
        String afterWait = ModelReadinessWait.notReadyHint(
                0,
                30,
                timedOut,
                List.of("Extended object validation (RUNNING)"),
                List.of());
        assertTrue(afterWait.contains("after waiting 30s"), afterWait);
        assertFalse(afterWait.contains("Pass waitSeconds"), afterWait);
        assertTrue(afterWait.contains("building or exporting"), afterWait);
    }
}
