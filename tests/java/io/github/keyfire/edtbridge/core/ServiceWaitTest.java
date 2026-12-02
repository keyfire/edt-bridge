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

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

import org.junit.jupiter.api.Test;

class ServiceWaitTest {

    @Test
    void returnsImmediatelyWithoutSleepingWhenServiceIsAlreadyAvailable() throws Exception {
        List<Long> sleeps = new ArrayList<>();
        String service = ServiceWait.await(
                () -> "manager",
                5_000L,
                250L,
                () -> 0L,
                sleeps::add);
        assertEquals("manager", service);
        assertTrue(sleeps.isEmpty());
    }

    @Test
    void waitsThroughTransientUnavailableExceptionsUntilServiceRegisters() throws Exception {
        AtomicInteger calls = new AtomicInteger();
        AtomicLong clock = new AtomicLong();
        List<Long> sleeps = new ArrayList<>();

        String service = ServiceWait.await(() -> {
            if (calls.incrementAndGet() < 3) {
                throw new IllegalStateException("IBmModelManager is unavailable or not registered");
            }
            return "registered";
        }, 2_000L, 250L, clock::get, ms -> {
            sleeps.add(ms);
            clock.addAndGet(TimeUnit.MILLISECONDS.toNanos(ms));
        });

        assertEquals("registered", service);
        assertEquals(3, calls.get());
        assertEquals(List.of(250L, 250L), sleeps);
    }

    @Test
    void stopsAtTimeoutAndReturnsNullWhenServiceNeverAppears() throws Exception {
        AtomicLong clock = new AtomicLong();
        List<Long> sleeps = new ArrayList<>();

        Object service = ServiceWait.await(() -> {
            throw new IllegalStateException("IBmModelManager is unavailable or not registered");
        }, 600L, 250L, clock::get, ms -> {
            sleeps.add(ms);
            clock.addAndGet(TimeUnit.MILLISECONDS.toNanos(ms));
        });

        assertNull(service);
        assertEquals(List.of(250L, 250L, 100L), sleeps);
    }

    @Test
    void zeroTimeoutPerformsSingleNonBlockingProbe() throws Exception {
        AtomicInteger calls = new AtomicInteger();
        Object service = ServiceWait.await(() -> {
            calls.incrementAndGet();
            return null;
        }, 0L, 250L, () -> 0L, ms -> fail("must not sleep when timeout is 0"));

        assertNull(service);
        assertEquals(1, calls.get());
    }

    @Test
    void unavailableMessageNamesServiceWaitAndRetryGuidance() {
        String msg = ServiceWait.unavailableMessage("IBmModelManager", 15_000L);
        assertTrue(msg.contains("IBmModelManager"), msg);
        assertTrue(msg.contains("15000 ms"), msg);
        assertTrue(msg.contains("servicesReady=true"), msg);
        assertTrue(msg.contains("retry"), msg);
    }
}
