package io.github.keyfire.edtbridge.edt;

import static org.junit.jupiter.api.Assertions.*;
import java.lang.reflect.Proxy;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import com._1c.g5.v8.dt.core.platform.IBmModelManager;
import org.junit.jupiter.api.Test;

class ProjectDiagnosticsRegressionTest {
    @Test
    void exactModulePathCountsANewDiskFileBeforeRefresh() {
        ProjectGateway.UnseenFiles files = new ProjectGateway.UnseenFiles();
        files.noteNew("src/CommonModules/Orders/Module.bsl",
                "src/CommonModules/Orders/Module.bsl", List.of());
        assertEquals(1, files.count);
        assertEquals(List.of("src/CommonModules/Orders/Module.bsl (new on disk)"), files.paths);
    }

    @Test
    void exactModulePathExcludesANeighboringNewFile() {
        ProjectGateway.UnseenFiles files = new ProjectGateway.UnseenFiles();
        files.noteNew("src/CommonModules/OrdersCopy/Module.bsl",
                "src/CommonModules/Orders/Module.bsl", List.of());
        assertEquals(0, files.count);
    }

    @Test
    void awaitBmModelManagerWaitsUntilServiceRegisters() {
        IBmModelManager stub = (IBmModelManager) Proxy.newProxyInstance(
                IBmModelManager.class.getClassLoader(),
                new Class<?>[] {IBmModelManager.class},
                (proxy, method, args) -> null);
        AtomicInteger calls = new AtomicInteger();

        IBmModelManager resolved = ProjectGateway.awaitBmModelManager(() -> {
            if (calls.incrementAndGet() < 3) {
                throw new IllegalStateException("IBmModelManager is unavailable or not registered");
            }
            return stub;
        }, 1_000L, 10L);

        assertSame(stub, resolved);
        assertEquals(3, calls.get());
    }

    @Test
    void awaitBmModelManagerThrowsActionableErrorWhenServiceNeverRegisters() {
        IllegalStateException err = assertThrows(IllegalStateException.class, () ->
                ProjectGateway.awaitBmModelManager(() -> {
                    throw new IllegalStateException("IBmModelManager is unavailable or not registered");
                }, 30L, 10L));
        assertTrue(err.getMessage().contains("IBmModelManager"), err.getMessage());
        assertTrue(err.getMessage().contains("servicesReady=true"), err.getMessage());
        assertTrue(err.getMessage().contains("retry"), err.getMessage());
    }
}
