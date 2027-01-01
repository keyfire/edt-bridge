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

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.locks.ReentrantLock;

import io.github.keyfire.edtbridge.core.AgentIdle;
import io.github.keyfire.edtbridge.core.AgentLeftovers;
import io.github.keyfire.edtbridge.core.AgentRecord;
import io.github.keyfire.edtbridge.core.AgentStop;
import io.github.keyfire.edtbridge.core.AgentUser;
import io.github.keyfire.edtbridge.core.BlankTemplates;
import io.github.keyfire.edtbridge.core.LoadPlan;
import io.github.keyfire.edtbridge.core.LoadSnapshot;
import io.github.keyfire.edtbridge.core.QuestionChoice;
import io.github.keyfire.edtbridge.core.PlatformSelection;
import io.github.keyfire.edtbridge.core.TreeRemoval;

import com._1c.g5.designer.ssh.client.DesignerClient;
import com._1c.g5.designer.ssh.client.IDesignerSession;
import com._1c.g5.designer.ssh.client.operation.ExtensionScope;
import com._1c.g5.designer.ssh.client.operation.IDbStructureChange;
import com._1c.g5.designer.ssh.client.operation.IExtensionProperties;

/**
 * Talking to an infobase through the DESIGNER AGENT - a long-lived configurator started with
 * {@code /AgentMode}, which takes commands over SSH.
 *
 * <p>This is the third transport to an infobase, and the only one that reaches everything. The other
 * two fall short: EDT's own synchronization cannot open a session against an infobase that
 * authenticates its users from outside the UI, and {@code ibcmd}'s {@code extension} mode has no 1C
 * credentials at all ({@code --user} is rejected outright), so the extensions of an authenticating
 * infobase are unreachable through it. The agent authenticates over SSH AS THE INFOBASE USER - an
 * infobase without users takes an empty name and password, one with users takes its own - which is
 * exactly the missing piece. It is also what the production CI drives.
 *
 * <p>The client is the platform's own: {@code com._1c.g5.designer.ssh.client}, shipped with EDT and
 * already on the bundle path, so this costs no third-party dependency.
 *
 * <p><b>An agent is expensive to start and cheap to keep.</b> Starting one launches a configurator and
 * opens its infobase session; a large configuration takes a while. So agents are cached per infobase
 * and reused across calls, and only ever stopped explicitly.
 *
 * <p>Two properties of the agent shape this code and are easy to get wrong:
 * <ul>
 * <li>it serves ONE SSH client at a time, so calls against the same agent are serialized here;</li>
 * <li>file arguments are sandboxed to {@code /AgentBaseDir} - an absolute path elsewhere is refused
 *     with "Directory access violation", and files are meant to travel over SFTP. Inside that
 *     directory the agent gives each SSH user its own subdirectory, mapped in
 *     {@code agentbasedir.json}.</li>
 * </ul>
 */
public final class DesignerAgentGateway {

    /** Where the agent's SSH server starts looking for a free port. */
    private static final int FIRST_PORT = 1543;
    private static final int LAST_PORT = 1600;

    /** The agent's {@code /Out} log inside its base directory - where it explains its own failures. */
    private static final String AGENT_LOG = "agent.log";

    /** How long to wait for a freshly started agent to accept connections. */
    private static final int START_TIMEOUT_SECONDS = 120;

    /** How many times to retry the SSH connect while the agent finishes coming up. */
    private static final int CONNECT_ATTEMPTS = 15;

    /** How often the reaper looks for agents that have been idle too long. */
    private static final int REAPER_PERIOD_SECONDS = 60;

    /** How long a stopping agent is given to leave on its own before it is killed. */
    private static final int SHUTDOWN_WAIT_SECONDS = 20;

    /**
     * How long a killed agent is given to actually disappear. A kill is a request: on Windows it
     * returns while the process is still tearing down, and the files it holds - its own log among
     * them - go only when it does.
     */
    private static final int KILL_WAIT_SECONDS = 5;

    /** Running agents, keyed by the infobase connection string they were started for. */
    private static final Map<String, Agent> AGENTS = new ConcurrentHashMap<>();

    /** Fixed stripe locks serializing start/forget per connection without unbounded map growth. */
    private static final Object[] CONNECTION_LOCKS = new Object[64];
    static {
        for (int i = 0; i < CONNECTION_LOCKS.length; i++) {
            CONNECTION_LOCKS[i] = new Object();
        }
    }

    private static Object connectionLock(String connection) {
        return CONNECTION_LOCKS[Math.floorMod(connection.hashCode(), CONNECTION_LOCKS.length)];
    }

    /**
     * Base directories THIS bridge process created, until they are removed again.
     *
     * <p>Kept apart from {@link #AGENTS} because it has to outlive the agent: a directory that
     * survives a stop is this run's unfinished business, and calling it the remains of an earlier
     * bridge process - which is what a directory found on disk otherwise means - hides that.
     */
    private static final Set<String> OWN_TRACES = ConcurrentHashMap.newKeySet();

    /** Started with the first agent; stops the ones that go idle. */
    private static ScheduledExecutorService reaper;

    private final PlatformGateway platform = new PlatformGateway();

    /** A running agent process and how to reach it. */
    public static final class Agent {
        public String infobase;            // label: how the caller named it
        public String connectionString;    // /F<path> or /S<server>\<ref>
        public int port;
        public long pid = -1;
        public String platformVersion;
        public String baseDir;
        public String user = "";
        /** The cluster session this agent's process opened; null for a file infobase or until known. */
        public String clusterSessionId;
        /** When an operation last ran against this agent - what the idle timeout is measured from. */
        public volatile long lastUsedMillis;
        /** When the process was started - the lower bound on the age of the session it opened. */
        public long startedAtMillis;
        String password = "";
        transient Process process;
        final ReentrantLock lock = new ReentrantLock();
        transient DesignerClient client;
        transient IDesignerSession session;
        /** The infobase connection belongs to the PROCESS, not to the SSH session that opened it. */
        boolean infobaseConnected;
        /** Set when stopping had to kill the process - then its cluster session needs ending too. */
        boolean killed;
        /**
         * The answer the CALLER chose for a platform question, and the question that actually came.
         * Both belong to the operation in flight, which holds {@link #lock} - so one field each is
         * enough, and both are cleared around the call rather than left to leak into the next one.
         */
        volatile String answer;
        volatile String question;
        volatile List<String> questionOptions = List.of();
        /** Whether the handler actually gave the platform an answer - see QuestionChoice. */
        volatile boolean answered;

        /** The trace this agent leaves for a later bridge process. Carries no credentials. */
        AgentRecord record() {
            AgentRecord r = new AgentRecord();
            r.connectionString = connectionString;
            r.label = infobase;
            r.port = port;
            r.pid = pid;
            r.user = user;
            r.platformVersion = platformVersion;
            r.startedAtMillis = startedAtMillis;
            r.host = localHost();
            r.clusterSessionId = clusterSessionId;
            return r;
        }
    }

    /** Result of starting, listing, stopping or sweeping agents. */
    public static final class AgentResult {
        public boolean ok;
        public boolean started;
        public boolean stopped;
        public final List<Agent> agents = new ArrayList<>();
        /** Base directories of agents an earlier bridge process left behind, with what is known of them. */
        public final List<Map<String, Object>> leftovers = new ArrayList<>();
        /** Configurator sessions EDT itself keeps for its infobases; the bridge does not own them. */
        public final List<Map<String, Object>> edtSessions = new ArrayList<>();
        /** Thick-client processes that are neither the bridge's agents nor EDT's, as pid and executable. */
        public final List<String> otherConfigurators = new ArrayList<>();
        public String plan;
        public String message;
    }

    /** What the platform says about the infobase's DATABASE configuration. */
    public static final class ConfigStateResult {
        public boolean ok;
        public String infobase;
        public String platform;
        public String extension;                     // null = the configuration itself
        /** True when the database configuration is up to date; false when an update is pending. */
        public Boolean databaseConfigUpToDate;
        public final List<String> pendingChanges = new ArrayList<>();
        public int pendingChangeCount;
        public String plan;
        public String message;
    }

    /** Extension properties as the infobase holds them. */
    public static final class ExtensionsResult {
        public boolean ok;
        public boolean applied;
        public String infobase;
        public String platform;
        public String name;
        public final List<Map<String, Object>> extensions = new ArrayList<>();
        public final List<String> changed = new ArrayList<>();
        public String plan;
        public String message;
    }

    /** Applying the database configuration. */
    public static final class UpdateResult {
        public boolean ok;
        public boolean applied;
        public String infobase;
        public String platform;
        public String extension;
        public String sessionTermination;
        public String answer;
        public String question;
        public final List<String> questionOptions = new ArrayList<>();
        public final List<String> changes = new ArrayList<>();
        public String plan;
        public String message;
    }

    // ── lifecycle ───────────────────────────────────────────────────────────────────────────────

    /**
     * Start an agent for an infobase EDT knows (by name or uuid), or return the running one.
     *
     * @param infobase        registered infobase name or uuid
     * @param user            infobase user; empty for an infobase without users
     * @param password        that user's password
     * @param platformVersion the build to start the configurator from (optional). Four digits pin
     *                        that build, which is what a server infobase needs - a designer of a
     *                        different build is refused by the server, not by us; three digits mean
     *                        the line and take its newest installed build.
     */
    public AgentResult start(String infobase, String user, String password, String platformVersion) {
        AgentResult r = new AgentResult();
        String malformed = PlatformSelection.problem(platformVersion);
        if (malformed != null) {
            r.message = malformed;
            return r;
        }
        Address resolved = resolveAddress(infobase);
        if (resolved.address == null) {
            r.message = resolved.problem;
            return r;
        }
        String connection = resolved.address;
        synchronized (connectionLock(connection)) {
            Agent running = AGENTS.get(connection);
            if (running != null && running.process != null && running.process.isAlive()) {
                // The identity is bound to the agent at start and the SSH session uses it, so a user
                // named here would never reach authentication. Handing the agent back anyway would do
                // the work as somebody else - or, with no user bound, die in a bare "Auth fail".
                if (!AgentUser.serves(running.user, user)) {
                    r.message = AgentUser.mismatch(running.user, user);
                    return r;
                }
                // A build is honoured to the digit; a LINE is served by any build OF THAT LINE. Measuring
                // the running agent against the newest build of the line instead turned away the very
                // agent the caller wanted: on a stand pinned to 8.5.1.1302, with 8.5.1.1464 also on disk,
                // a request for the line 8.5.1 refused the running 8.5.1.1302 and advised a restart -
                // which would have started 8.5.1.1464, the build that stand's server refuses. And the
                // disk is not touched at all when the running agent already serves.
                if (!PlatformSelection.reusable(running.platformVersion, platformVersion)) {
                    List<PlatformGateway.DiskPlatform> scanned = platform.scanFullPlatforms();
                    PlatformGateway.DiskPlatform wanted = findDesignerInstall(scanned, platformVersion);
                    if (wanted == null) {
                        r.message = PlatformSelection.unavailable("full install with a configurator",
                                platformVersion,
                                PlatformGateway.versionsCarrying(scanned, "1cv8.exe", "1cv8"));
                        return r;
                    }
                    r.message = PlatformSelection.alreadyRunning(running.platformVersion,
                            platformVersion, wanted.version);
                    return r;
                }
                r.ok = true;
                r.agents.add(running);
                r.message = "an agent for " + resolved.label + " is already running on port " + running.port;
                return r;
            }
            // Before starting anything: remains hold the very lock this agent is about to ask for, and the
            // failure they cause ("Ошибка блокировки информационной базы для конфигурирования") reads as if
            // somebody else were configuring the infobase. Swept on EVERY start, not once per bridge
            // process - an agent can also die while the bridge that started it lives on, and that is
            // precisely the case a once-per-process sweep would never reach.
            List<String> swept = sweep(false);
            List<PlatformGateway.DiskPlatform> scanned = platform.scanFullPlatforms();
            PlatformGateway.DiskPlatform install = findDesignerInstall(scanned, platformVersion);
            if (install == null) {
                r.message = PlatformSelection.unavailable("full install with a configurator", platformVersion,
                        PlatformGateway.versionsCarrying(scanned, "1cv8.exe", "1cv8"));
                return r;
            }
            Path exe = PlatformGateway.firstExisting(install.binDir, "1cv8.exe", "1cv8");
            if (exe == null) {
                r.message = "the install at " + install.binDir + " has no 1cv8 executable";
                return r;
            }
            int port = freePort();
            if (port < 0) {
                r.message = "no free port for the agent in " + FIRST_PORT + ".." + LAST_PORT;
                return r;
            }

            Agent agent = new Agent();
            agent.infobase = resolved.label;
            agent.connectionString = connection;
            agent.port = port;
            agent.platformVersion = install.version;
            agent.user = user == null ? "" : user;
            agent.password = password == null ? "" : password;
            agent.startedAtMillis = System.currentTimeMillis();
            agent.lastUsedMillis = agent.startedAtMillis;
            r.plan = "Start a configurator agent " + install.version + " for " + resolved.label
                    + " on 127.0.0.1:" + port;

            Path baseDir = null;
            try {
                baseDir = Files.createTempDirectory(AgentRecord.BASE_DIR_PREFIX);
                OWN_TRACES.add(baseDir.toAbsolutePath().toString());
                agent.baseDir = baseDir.toString();
                Path log = baseDir.resolve(AGENT_LOG);
                // The parameters are glued to their values (/FD:\base, /AgentPort1543): that is the
                // platform's own convention, and a shell that rewrites slash-arguments into paths (git
                // bash does) breaks the launch silently - the process starts and does nothing.
                List<String> cmd = List.of(exe.toString(), "DESIGNER", connection,
                        "/AgentMode",
                        "/AgentListenAddress" + "127.0.0.1",
                        "/AgentPort" + port,
                        "/AgentSSHHostKeyAuto",
                        "/AgentBaseDir" + baseDir,
                        "/Out" + log,
                        "/DisableStartupDialogs", "/DisableStartupMessages");
                ProcessBuilder pb = new ProcessBuilder(cmd);
                pb.redirectErrorStream(true);
                pb.redirectOutput(ProcessBuilder.Redirect.DISCARD);
                agent.process = pb.start();
                agent.pid = agent.process.pid();

                if (!awaitPort(port, agent.process)) {
                    String why = readAgentLog(log);
                    agent.process.destroyForcibly();
                    removeTrace(baseDir);
                    r.message = "the agent did not start listening on port " + port
                            + (why.isBlank() ? "" : ": " + why);
                    return r;
                }
            } catch (IOException ex) {
                if (agent.process != null) {
                    agent.process.destroyForcibly();
                }
                removeTrace(baseDir);
                r.message = "could not start the agent: " + GatewaySupport.describeCause(ex);
                return r;
            }

            AGENTS.put(connection, agent);
            writeRecord(agent);
            startReaper();
            r.ok = true;
            r.started = true;
            r.agents.add(agent);
            r.message = "agent " + install.version + " for " + resolved.label
                    + " listening on 127.0.0.1:" + port
                    + (swept.isEmpty() ? "" : ". Swept before starting: " + String.join("; ", swept));
            return r;
        }
    }

    /** Agents this bridge has running, plus what earlier bridge processes left behind. */
    public AgentResult list() {
        AgentResult r = new AgentResult();
        r.ok = true;
        AGENTS.values().removeIf(a -> a.process == null || !a.process.isAlive());
        r.agents.addAll(AGENTS.values());
        r.leftovers.addAll(inspectLeftovers());
        EdtDesignerSessions.Inventory edt = EdtDesignerSessions.inventory();
        Set<Long> known = new HashSet<>();
        for (Agent a : r.agents) known.add(a.pid);
        for (EdtDesignerSessions.Session session : edt.sessions) {
            r.edtSessions.add(session.describe());
            if (session.pid != null) known.add(session.pid);
        }
        r.otherConfigurators.addAll(configuratorProcessList(known));
        long idle = idleMinutes();
        String leftovers = AgentLeftovers.summary(countLeftovers(r, AgentLeftovers.FROM_THIS_PROCESS),
                countLeftovers(r, AgentLeftovers.FROM_EARLIER_PROCESS));
        r.message = (r.agents.isEmpty() ? "no agent is running" : r.agents.size() + " agent(s) running")
                + (idle > 0 ? ", idle timeout " + idle + " min" : ", idle timeout off")
                + (leftovers.isEmpty() ? "" : ", " + leftovers)
                + (edt.problem != null ? "; " + edt.problem
                        : edt.sessions.isEmpty() ? "; EDT keeps no designer session"
                        : "; EDT keeps " + edt.sessions.size() + " designer session(s) of its own, see edtSessions")
                + (r.otherConfigurators.isEmpty() ? "" : "; " + r.otherConfigurators.size()
                        + " other configurator process(es), see otherConfigurators");
        return r;
    }

    /**
     * Clear what earlier bridge processes left behind: the Designer session of an agent whose process
     * is gone, and its base directory. Agents still RUNNING from an earlier bridge process are only
     * reported unless {@code stopRunning} says otherwise - the bridge restarts more often than the
     * agents it started, and ending somebody's live session is not a side effect to hide.
     */
    public AgentResult sweepLeftovers(boolean stopRunning) {
        AgentResult r = new AgentResult();
        r.ok = true;
        List<String> done = sweep(stopRunning);
        r.agents.addAll(AGENTS.values());
        r.leftovers.addAll(inspectLeftovers());
        r.message = done.isEmpty() ? "nothing to sweep" : String.join("; ", done);
        return r;
    }

    /**
     * Close the configurator session EDT keeps for one infobase registered in it, the way EDT closes
     * it itself. Only that infobase's session is touched; the bridge's own agents are stopped by
     * {@link #stop}, and processes nobody registered are reported by {@link #list}, never killed.
     */
    public AgentResult stopEdt(String infobase) {
        AgentResult r = new AgentResult();
        var reference = EdtDesignerSessions.findInfobase(infobase);
        if (reference == null) {
            r.message = "EDT has no registered infobase " + (infobase == null ? "(none given)" : "\"" + infobase + "\"")
                    + "; its designer sessions are keyed by registered infobases - see edt_infobases";
            return r;
        }
        try {
            String done = EdtDesignerSessions.release(reference);
            r.ok = true;
            r.stopped = done != null;
            r.message = done == null ? "EDT keeps no designer session for " + reference.getName()
                    : done + " for " + reference.getName();
        } catch (ReflectiveOperationException | RuntimeException failure) {
            Throwable cause = failure instanceof java.lang.reflect.InvocationTargetException invocation
                    && invocation.getCause() != null ? invocation.getCause() : failure;
            r.message = "EDT did not close its designer session for " + reference.getName() + ": "
                    + cause.getClass().getSimpleName() + (cause.getMessage() == null ? "" : ": " + cause.getMessage());
        }
        EdtDesignerSessions.Inventory after = EdtDesignerSessions.inventory();
        for (EdtDesignerSessions.Session session : after.sessions) r.edtSessions.add(session.describe());
        return r;
    }

    /** How many of the reported leftovers came from where. */
    private static int countLeftovers(AgentResult r, String origin) {
        int count = 0;
        for (Map<String, Object> leftover : r.leftovers) {
            if (origin.equals(leftover.get("origin"))) {
                count++;
            }
        }
        return count;
    }

    /** Stop the agent for an infobase - politely first ({@code common shutdown}), then for real. */
    public AgentResult stop(String infobase) {
        AgentResult r = new AgentResult();
        Agent agent = lookup(infobase);
        if (agent == null) {
            return stopRemains(infobase, r);
        }
        stopAgent(agent);
        r.ok = true;
        r.stopped = true;
        r.message = "the agent for " + agent.infobase + " was stopped";
        return r;
    }

    /**
     * No agent of ours is running for this infobase - so finish what the dead one left.
     *
     * <p>"No agent is running" used to be the whole answer, and it was half the truth: an agent whose
     * process has died is dropped from the registry the moment anything looks it up, but its base
     * directory stays, and with it the record naming the Designer session it opened - the session that
     * holds the infobase's configuration lock until some later {@code sweep} or {@code start} gets to
     * it. The caller asked for this infobase to have no agent, and those remains are exactly what
     * stands in the way, so they are cleared here and NAMED in the answer.
     *
     * <p>This infobase's remains only. A stop is not a sweep: a directory belonging to another base is
     * none of its business, and an agent that is still ALIVE is not remains at all - it is reported
     * and left where it is, because ending somebody's live session is not a side effect to hide.
     */
    private AgentResult stopRemains(String infobase, AgentResult r) {
        r.ok = true;
        Address resolved = resolveAddress(infobase);
        String label = resolved.label == null ? infobase : resolved.label;
        if (resolved.address == null) {
            r.message = AgentStop.noAgent(label);
            return r;
        }
        List<String> done = new ArrayList<>();
        for (Path dir : leftoverDirs(ownBaseDirs())) {
            AgentRecord record = AgentRecord.read(dir);
            if (record == null || !resolved.address.equalsIgnoreCase(record.connectionString)) {
                continue;
            }
            if (agentProcessAlive(record)) {
                r.message = AgentStop.remainsRunning(label, record.pid, origin(dir));
                r.leftovers.addAll(inspectLeftovers());
                return r;
            }
            done.add(endRecordedSession(record));
            done.add(removeTrace(dir)
                    ? "removed its base directory " + dir
                    : "could not remove its base directory " + dir + " - something still holds a file"
                            + " inside");
        }
        r.message = done.isEmpty() ? AgentStop.noAgent(label) : AgentStop.remainsSwept(label, done);
        return r;
    }

    /** Shut an agent down politely, then for real; forget it and sweep its base directory. */
    private static void stopAgent(Agent agent) {
        agent.lock.lock();
        try {
            stopLocked(agent);
        } finally {
            agent.lock.unlock();
        }
        forget(agent);
    }

    /**
     * The stopping itself, with the agent's lock already held by the caller.
     *
     * <p>The polite shutdown is asked for and then WAITED OUT, which is not politeness for its own
     * sake: killing the process instead leaves its Designer session in the cluster - the very orphan
     * the sweep exists for - and the process holds its own log file open, so the base directory
     * survives too. Measured: an agent killed straight after the shutdown request left a live session
     * behind; one given time to leave took its session with it.
     *
     * <p>But it is offered, not paid for blindly. Asking needs a live SSH session, and an agent that
     * has lost its own makes the bridge reopen one through the full reconnect loop - fifteen attempts
     * against a door that is not going to open. That is the minute and a half a stop used to take in
     * exactly the state where the politeness buys nothing: no infobase connection means no session in
     * the cluster, so there is no orphan to avoid. {@link AgentStop#connectAttempts} decides; when it
     * says nothing is worth asking, the wait that follows goes too - a request never sent has nothing
     * to be waited out.
     */
    private static void stopLocked(Agent agent) {
        int attempts = AgentStop.connectAttempts(agent.session != null, agent.infobaseConnected);
        boolean asked = false;
        if (attempts > 0) {
            try {
                IDesignerSession live = session(agent, attempts);
                // Reached the agent, so the request goes out: whether its answer comes back is
                // another matter, and either way the agent has heard it and is worth waiting for.
                asked = true;
                live.common().shutdown().exec(Duration.ofMinutes(1));
            } catch (Exception politeFailed) {
                // the process is going away regardless
            }
        }
        dropSession(agent);
        if (agent.process == null) {
            return;
        }
        if (asked) {
            try {
                agent.process.waitFor(SHUTDOWN_WAIT_SECONDS, TimeUnit.SECONDS);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
        }
        if (!agent.process.isAlive()) {
            return;
        }
        agent.process.destroy();
        if (agent.process.isAlive()) {
            agent.process.destroyForcibly();
        }
        // A kill is a request, not a fact: it returns while the process is still going, and the
        // process holds its own log file. Removing the base directory before it has really gone
        // leaves that log - and with it the directory - behind, which is how a stop used to end in a
        // trace nobody had asked for.
        try {
            agent.process.waitFor(KILL_WAIT_SECONDS, TimeUnit.SECONDS);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
        }
        // It had to be killed, so its session is where a crash would have left it. We know which one.
        agent.killed = true;
    }

    /** Drop the stopped agent, end a session it left behind, and remove its trace on disk. */
    private static void forget(Agent agent) {
        if (agent.connectionString != null) {
            synchronized (connectionLock(agent.connectionString)) {
                AGENTS.remove(agent.connectionString, agent);
            }
        }
        if (agent.killed && agent.clusterSessionId != null) {
            new DesignerAgentGateway().endRecordedSession(agent.record());
        }
        if (agent.baseDir != null) {
            removeTrace(Path.of(agent.baseDir));
        }
    }

    /**
     * Remove an agent's base directory, waiting out a process that is still letting go of it.
     *
     * <p>A directory that survives even the wait stays in {@link #OWN_TRACES}, so a later listing
     * calls it what it is - this run's leftover - instead of blaming an earlier bridge process.
     */
    private static boolean removeTrace(Path baseDir) {
        if (baseDir == null) {
            return true;
        }
        boolean gone = TreeRemoval.deleteWaiting(baseDir);
        if (gone) {
            OWN_TRACES.remove(baseDir.toAbsolutePath().toString());
        }
        return gone;
    }

    /**
     * A FILE infobase pays for a standing agent with the base itself: the designer process holds
     * the file open, so the next batch designer - or a human opening the configurator - is refused
     * with "the infobase is already opened in Designer". A server infobase keeps its agent between
     * calls (starting one is slow, and the cluster tolerates a designer session); a file one gives
     * it up after every operation - reconnecting to a local file is cheap, the lock is not.
     */
    private static void releaseFileInfobaseAgent(Agent agent) {
        if (agent != null && agent.connectionString != null && agent.connectionString.startsWith("/F")) {
            stopAgent(agent);
        }
    }

    // ── remains left on disk ────────────────────────────────────────────────────────────────────

    /**
     * A crash - an exception, a dropped MCP connection, a killed process - takes the agent with it and
     * leaves its Designer session in the cluster, holding the infobase's configuration lock. The next
     * call then fails with "Ошибка блокировки информационной базы для конфигурирования", which reads as
     * if somebody else were configuring the infobase; the cure used to be finding that session by hand.
     *
     * <p>Ownership is PROVEN, not guessed. Every agent writes an {@link AgentRecord} into its own
     * temporary base directory - a clean stop removes the directory, a crash leaves it - and records the
     * id of the cluster session it opened. The sweep ends exactly that session, and only when the
     * process that owned it is gone. The obvious heuristic - "a Designer session from this host under
     * this user" - is NOT used and must not be: EDT starts agents of its own for the infobases its
     * projects are bound to, and they look exactly the same from the cluster's side.
     */
    private List<String> sweep(boolean stopRunning) {
        List<String> report = new ArrayList<>();
        int withoutRecord = 0;
        int stubborn = 0;
        Set<String> ours = ownBaseDirs();
        for (Path dir : leftoverDirs(ours)) {
            AgentRecord record = AgentRecord.read(dir);
            if (record == null) {
                // A directory without a record: left by a bridge older than this feature, by an agent
                // that died between creating the directory and writing the file, or by a stop whose
                // removal took the record and stopped at the log. Nothing here identifies a session,
                // so say so instead of guessing at one - and count them rather than name them,
                // because years of crashes add up to a page of noise.
                withoutRecord++;
                if (!removeTrace(dir)) {
                    stubborn++;
                }
                continue;
            }
            boolean alive = agentProcessAlive(record);
            if (alive && !stopRunning) {
                report.add("agent for " + record.label + " (pid " + record.pid + ") is still running"
                        + " from " + origin(dir) + " - left alone");
                continue;
            }
            if (alive) {
                ProcessHandle.of(record.pid).ifPresent(ProcessHandle::destroyForcibly);
                report.add("stopped the agent for " + record.label + " (pid " + record.pid + ")");
            }
            report.add(endRecordedSession(record));
            if (!removeTrace(dir)) {
                stubborn++;
            }
        }
        if (withoutRecord > 0) {
            report.add(withoutRecord + " base director" + (withoutRecord == 1 ? "y" : "ies")
                    + " without a record swept (nothing in them identifies a session)");
        }
        if (stubborn > 0) {
            report.add(stubborn + " base director" + (stubborn == 1 ? "y" : "ies")
                    + " could not be removed - something still holds a file inside");
        }
        return report;
    }

    /** What is left on disk, as plain maps for the tool layer, each saying whose remains it is. */
    private List<Map<String, Object>> inspectLeftovers() {
        List<Map<String, Object>> out = new ArrayList<>();
        Set<String> ours = ownBaseDirs();
        for (Path dir : leftoverDirs(ours)) {
            Map<String, Object> m = new java.util.LinkedHashMap<>();
            m.put("baseDir", dir.toString());
            m.put("origin", origin(dir));
            AgentRecord record = AgentRecord.read(dir);
            if (record == null) {
                m.put("state", "no record");
            } else {
                m.put("infobase", record.label);
                m.put("connectionString", record.connectionString);
                m.put("pid", record.pid);
                m.put("user", record.user);
                m.put("clusterSessionId", record.clusterSessionId);
                m.put("state", agentProcessAlive(record) ? "running" : "orphaned");
            }
            out.add(m);
        }
        return out;
    }

    /**
     * Whose remains this directory is. Ours when this process created it and has not managed to take
     * it away again - which is knowledge, not a guess, and the difference matters to the reader: a
     * trace of this run means a stop that did not finish here, not somebody else's crash.
     */
    private static String origin(Path dir) {
        return OWN_TRACES.contains(dir.toAbsolutePath().toString())
                ? AgentLeftovers.FROM_THIS_PROCESS
                : AgentLeftovers.FROM_EARLIER_PROCESS;
    }

    /** Base directories in the temporary area that are not those of an agent this process runs. */
    private static List<Path> leftoverDirs(Set<String> ours) {
        List<Path> found = new ArrayList<>();
        Path tmp = Path.of(System.getProperty("java.io.tmpdir", "."));
        try (DirectoryStream<Path> dirs =
                Files.newDirectoryStream(tmp, AgentRecord.BASE_DIR_PREFIX + "*")) {
            for (Path dir : dirs) {
                if (Files.isDirectory(dir) && !ours.contains(dir.toAbsolutePath().toString())) {
                    found.add(dir);
                }
            }
        } catch (IOException unreadable) {
            // no temporary area to sweep is not a failure of the caller's operation
        }
        return found;
    }

    /**
     * Base directories of agents this process runs and whose process is ALIVE. The liveness check is
     * the point: an agent that died under a living bridge is still in the map, and shielding its
     * directory would leave exactly the orphan this sweep exists for.
     */
    private static Set<String> ownBaseDirs() {
        Set<String> ours = new HashSet<>();
        for (Agent a : AGENTS.values()) {
            if (a.baseDir != null && a.process != null && a.process.isAlive()) {
                ours.add(Path.of(a.baseDir).toAbsolutePath().toString());
            }
        }
        return ours;
    }

    /**
     * Is the process named by the record still the agent it was?
     *
     * <p>A bare "does this pid exist" would be a lie waiting to happen - pids are reused - so the
     * process also has to BE a designer and be no older than the record. Both checks are cheap and
     * together they make a stale record indistinguishable from a dead one, which is what we want.
     */
    private static boolean agentProcessAlive(AgentRecord record) {
        if (record.pid <= 0) {
            return false;
        }
        return ProcessHandle.of(record.pid)
                .filter(ProcessHandle::isAlive)
                .map(handle -> {
                    String command = handle.info().command().orElse("").toLowerCase();
                    if (!command.contains("1cv8")) {
                        return false;
                    }
                    return handle.info().startInstant()
                            .map(started -> started.toEpochMilli() >= record.startedAtMillis - 60_000L)
                            .orElse(true);
                })
                .orElse(false);
    }

    /** End the cluster session the dead agent recorded, and say plainly when there is nothing to end. */
    private String endRecordedSession(AgentRecord record) {
        String who = "agent for " + record.label;
        if (!record.isServerInfobase()) {
            return who + ": file infobase, no cluster session to end";
        }
        if (record.clusterSessionId == null) {
            return who + ": died before it opened an infobase session - nothing to end";
        }
        ClusterGateway cluster = new ClusterGateway();
        ClusterGateway.SessionsResult listed = cluster.sessions(record.clusterServer(),
                record.clusterInfobase(), "Designer", null, null, null, null, record.platformVersion);
        if (!listed.ok) {
            return who + ": could not ask the cluster about session " + record.clusterSessionId
                    + " (" + listed.message + ")";
        }
        boolean present = listed.sessions.stream()
                .anyMatch(s -> record.clusterSessionId.equalsIgnoreCase(s.id));
        if (!present) {
            return who + ": its session " + record.clusterSessionId + " is already gone";
        }
        ClusterGateway.SessionsResult ended = cluster.terminate(record.clusterServer(),
                record.clusterInfobase(), "Designer", List.of(record.clusterSessionId),
                null, null, null, null, record.platformVersion,
                "edt-bridge: sweeping the session of an agent whose process is gone", true, true);
        return ended.applied
                ? who + ": ended its orphaned session " + record.clusterSessionId
                : who + ": could not end session " + record.clusterSessionId + " (" + ended.message + ")";
    }

    /**
     * The Designer sessions the cluster shows for this agent's infobase right now, or null when the
     * question does not apply (a file infobase) or cannot be asked (no rac, a cluster that wants
     * credentials we were not given). Null means "no snapshot", which is not the same as "none".
     */
    private static Set<String> designerSessionIds(Agent agent) {
        if (!io.github.keyfire.edtbridge.core.DesignerAddress.isServer(agent.connectionString)) {
            return null;
        }
        try {
            ClusterGateway.SessionsResult listed = new ClusterGateway().sessions(
                    io.github.keyfire.edtbridge.core.DesignerAddress.serverHost(agent.connectionString),
                    io.github.keyfire.edtbridge.core.DesignerAddress
                            .serverReference(agent.connectionString),
                    "Designer", null, null, null, null, agent.platformVersion);
            if (!listed.ok) {
                return null;
            }
            Set<String> ids = new HashSet<>();
            listed.sessions.forEach(s -> ids.add(s.id));
            return ids;
        } catch (RuntimeException cannotAsk) {
            return null;
        }
    }

    /**
     * Learn which cluster session this agent just opened, by taking the difference against the snapshot
     * from before the connection. This is the whole basis of a safe sweep: without an id of its own,
     * the only way to find the remains later is the host-and-user heuristic, which cannot tell our
     * agent from the developer's own configurator.
     *
     * <p>Deliberately gives up rather than guesses. More than one new session in that window (someone
     * else opened a configurator in the same seconds) leaves the record without an id, and a later
     * sweep then says the agent died before it connected instead of ending a stranger's session.
     */
    private static void rememberOwnSession(Agent agent, Set<String> before) {
        if (before == null) {
            return;
        }
        String host = localHost();
        List<String> fresh = new ArrayList<>();
        ClusterGateway.SessionsResult listed = new ClusterGateway().sessions(
                io.github.keyfire.edtbridge.core.DesignerAddress.serverHost(agent.connectionString),
                io.github.keyfire.edtbridge.core.DesignerAddress.serverReference(agent.connectionString),
                "Designer", null, null, null, null, agent.platformVersion);
        if (!listed.ok) {
            return;
        }
        for (ClusterGateway.Session s : listed.sessions) {
            if (before.contains(s.id)) {
                continue;
            }
            if (host != null && s.host != null && !host.equalsIgnoreCase(s.host)) {
                continue;
            }
            if (!agent.user.isBlank() && s.userName != null && !agent.user.equalsIgnoreCase(s.userName)) {
                continue;
            }
            fresh.add(s.id);
        }
        if (fresh.size() == 1) {
            agent.clusterSessionId = fresh.get(0);
            writeRecord(agent);
        }
    }

    /** Write the agent's trace; a failure here costs the sweep, not the operation. */
    private static void writeRecord(Agent agent) {
        if (agent.baseDir == null) {
            return;
        }
        try {
            agent.record().write(Path.of(agent.baseDir));
        } catch (IOException unwritable) {
            // The agent works without its record - only a later sweep would have used it.
        }
    }

    /** This machine's name, as the cluster reports the host of a client session. */
    private static String localHost() {
        try {
            return java.net.InetAddress.getLocalHost().getHostName();
        } catch (java.net.UnknownHostException unknown) {
            return System.getenv("COMPUTERNAME");
        }
    }

    // ── idle timeout ────────────────────────────────────────────────────────────────────────────

    /**
     * A standing agent of a SERVER infobase costs a client license and a Designer session for as long
     * as it lives, and on a stand with a small pool that is a seat taken from a person. Keeping it is
     * still right - starting one opens a large configuration and is slow - but keeping it FOREVER after
     * the work is done is not, and until now the only thing that stopped one was somebody remembering.
     *
     * <p>Configured by {@code edt.bridge.agent-idle-minutes} / {@code EDT_BRIDGE_AGENT_IDLE_MINUTES} /
     * the {@code agentIdleMinutes} preference; see {@link AgentIdle} for the defaults and for switching
     * it off. A file infobase's agent is released after every operation anyway, for a harder reason.
     */
    private static synchronized void startReaper() {
        if (reaper != null || idleMinutes() <= 0) {
            return;
        }
        reaper = Executors.newSingleThreadScheduledExecutor(runnable -> {
            Thread t = new Thread(runnable, "edt-bridge-agent-reaper");
            t.setDaemon(true);
            return t;
        });
        reaper.scheduleWithFixedDelay(DesignerAgentGateway::reapIdleAgents,
                REAPER_PERIOD_SECONDS, REAPER_PERIOD_SECONDS, TimeUnit.SECONDS);
    }

    private static void reapIdleAgents() {
        long minutes = idleMinutes();
        if (minutes <= 0) {
            return;
        }
        long now = System.currentTimeMillis();
        for (Agent agent : new LinkedHashSet<>(AGENTS.values())) {
            if (!AgentIdle.expired(agent.lastUsedMillis, now, minutes)) {
                continue;
            }
            // Never interrupt an operation. A call in flight holds the lock, and an agent that busy is
            // not idle - it simply has not stamped itself yet. Taking the lock here (rather than
            // letting stopAgent take it) also closes the window in which a call could start between
            // the decision and the stop and be cut off mid-operation.
            if (!agent.lock.tryLock()) {
                continue;
            }
            boolean stopped = false;
            try {
                if (AgentIdle.expired(agent.lastUsedMillis, System.currentTimeMillis(), minutes)) {
                    stopLocked(agent);
                    stopped = true;
                }
            } catch (RuntimeException stopFailed) {
                // an agent that will not die is reported by the next list(), not by a crashed reaper
            } finally {
                agent.lock.unlock();
            }
            if (stopped) {
                forget(agent);
            }
        }
    }

    /** The configured idle timeout in minutes; 0 when the reaper is switched off. */
    private static long idleMinutes() {
        String configured = System.getProperty("edt.bridge.agent-idle-minutes",
                System.getenv("EDT_BRIDGE_AGENT_IDLE_MINUTES"));
        if (configured == null || configured.isBlank()) {
            configured = io.github.keyfire.edtbridge.EdtBridgePrefs
                    .get(io.github.keyfire.edtbridge.EdtBridgePrefs.KEY_AGENT_IDLE_MINUTES);
        }
        return AgentIdle.minutes(configured);
    }

    // ── operations ──────────────────────────────────────────────────────────────────────────────

    /**
     * Ask the platform whether the DATABASE configuration is the one the infobase holds - the
     * question every "did my update actually land" comes down to, since a session executes the
     * database configuration, not the main one.
     *
     * <p>The answer comes from the platform itself: the update is started and its confirmation is
     * REFUSED. When an update is pending, the platform hands over the full list of structure changes
     * and waits - refusing leaves the infobase untouched (verified: the same list is offered again on
     * the next call). When nothing is pending, no confirmation is asked and no change is reported.
     *
     * <p>This replaces comparing dumped configuration files, which gave false negatives: a dynamic
     * update leaves the two containers different even when the platform considers them equal.
     */
    public ConfigStateResult databaseConfigState(String infobase, String extension, String user,
            String password, String platformVersion) {
        ConfigStateResult r = new ConfigStateResult();
        r.infobase = infobase;
        r.extension = extension;
        Ensured ensured = ensure(infobase, user, password, platformVersion);
        if (ensured.agent == null) {
            r.message = ensured.problem;
            return r;
        }
        Agent agent = ensured.agent;
        r.platform = agent.platformVersion;
        r.plan = "Ask the configurator agent what a database-configuration update would change in "
                + agent.infobase + (extension == null ? "" : ", extension " + extension)
                + ", and refuse it";

        agent.lock.lock();
        try {
            return withSession(agent, s -> {
                List<String> collected = new ArrayList<>();
                boolean[] refused = {false};
                var step = s.configure().updateDatabaseConfiguration();
                if (extension != null && !extension.isBlank()) {
                    step = step.extension(extension.trim());
                }
                try {
                    step.onConfirm(changes -> {
                        for (IDbStructureChange c : changes) {
                            collected.add("[" + c.getType() + "] " + c.getMessage());
                        }
                        refused[0] = true;
                        return false; // read-only: never apply from a state query
                    }).exec(Duration.ofHours(1));
                } catch (Exception cancelled) {
                    // Refusing the confirmation IS how this question gets asked, and the client
                    // reports that refusal by throwing. Only an exception we did not cause is a
                    // failure.
                    if (!refused[0]) {
                        throw cancelled;
                    }
                }

                r.pendingChanges.addAll(collected);
                r.pendingChangeCount = collected.size();
                r.databaseConfigUpToDate = collected.isEmpty();
                r.ok = true;
                // "Nothing to apply" is read off the STRUCTURE changes, and a change that touches no
                // table reports none of them - so an empty list is not proof that sessions run the
                // current code. Saying "up to date" flat out would be the same overclaim the
                // equality note warns about one level up.
                r.message = collected.isEmpty()
                        ? "no STRUCTURE changes are pending. That is not proof the code is applied: a "
                          + "change that alters no table structure reports nothing here, and the "
                          + "platform offers to apply it dynamically only when the update is run."
                        : "an update is PENDING: " + collected.size() + " structure change(s) are waiting, so "
                          + "sessions still execute the previous configuration. Nothing was applied.";
                return r;
            });
        } catch (Exception ex) {
            dropSession(agent, ex);
            r.message = "the agent could not report the state: " + describe(ex);
        } finally {
            agent.lock.unlock();
        }
        return r;
    }

    /** Read the properties of the infobase's extensions - including {@code active}. */
    public ExtensionsResult extensionProperties(String infobase, String name, String user,
            String password, String platformVersion) {
        ExtensionsResult r = new ExtensionsResult();
        r.infobase = infobase;
        r.name = name;
        Ensured ensured = ensure(infobase, user, password, platformVersion);
        if (ensured.agent == null) {
            r.message = ensured.problem;
            return r;
        }
        Agent agent = ensured.agent;
        r.platform = agent.platformVersion;
        r.plan = "Read extension properties of " + agent.infobase + " through the configurator agent";

        agent.lock.lock();
        try {
            return withSession(agent, s -> {
                var get = s.extensions().properties().get();
                List<IExtensionProperties> props = (name == null || name.isBlank())
                        ? get.allExtensions().exec(Duration.ofMinutes(10))
                        : get.extension(name.trim()).exec(Duration.ofMinutes(10));
                r.extensions.clear();  // a retried first attempt must not double the list
                for (IExtensionProperties p : props) {
                    r.extensions.add(describe(p));
                }
                r.ok = true;
                r.message = r.extensions.size() + " extension(s)";
                return r;
            });
        } catch (Exception ex) {
            dropSession(agent, ex);
            r.message = "the agent could not read extension properties: " + describe(ex);
        } finally {
            agent.lock.unlock();
        }
        return r;
    }

    /**
     * Set properties of one extension in the infobase. Dry-run by default: without {@code apply} it
     * reports what would change, which is the point - switching an extension off is a live change to a
     * running infobase.
     */
    public ExtensionsResult setExtensionProperties(String infobase, String name, Boolean active,
            Boolean safeMode, Boolean unsafeActionProtection, Boolean usedInDistributedInfobase,
            String securityProfile, String scope, String user, String password, String platformVersion,
            boolean apply) {
        ExtensionsResult r = new ExtensionsResult();
        r.infobase = infobase;
        r.name = name;
        if (name == null || name.isBlank()) {
            r.message = "an extension name is required";
            return r;
        }
        List<String> wanted = new ArrayList<>();
        if (active != null) {
            wanted.add("active=" + active);
        }
        if (safeMode != null) {
            wanted.add("safeMode=" + safeMode);
        }
        if (unsafeActionProtection != null) {
            wanted.add("unsafeActionProtection=" + unsafeActionProtection);
        }
        if (usedInDistributedInfobase != null) {
            wanted.add("usedInDistributedInfobase=" + usedInDistributedInfobase);
        }
        if (securityProfile != null) {
            wanted.add("securityProfile=" + securityProfile);
        }
        if (scope != null) {
            wanted.add("scope=" + scope);
        }
        if (wanted.isEmpty()) {
            r.message = "nothing to set - pass at least one property";
            return r;
        }
        Ensured ensured = ensure(infobase, user, password, platformVersion);
        if (ensured.agent == null) {
            r.message = ensured.problem;
            return r;
        }
        Agent agent = ensured.agent;
        r.platform = agent.platformVersion;
        r.plan = "Set " + String.join(", ", wanted) + " on extension " + name + " in " + agent.infobase;

        agent.lock.lock();
        try {
            return withSession(agent, s -> {
                // a retried first attempt must not double the accumulated lists
                r.extensions.clear();
                r.changed.clear();
                var before = s.extensions().properties().get().extension(name.trim())
                        .exec(Duration.ofMinutes(10));
                for (IExtensionProperties p : before) {
                    r.extensions.add(describe(p));
                }
                r.ok = true;
                if (!apply) {
                    r.message = "dry-run: nothing changed. Re-call with apply=true to set "
                            + String.join(", ", wanted) + ".";
                    return r;
                }
                var set = s.extensions().properties().set().extension(name.trim());
                if (active != null) {
                    set = set.active(active);
                }
                if (safeMode != null) {
                    set = set.safeMode(safeMode);
                }
                if (unsafeActionProtection != null) {
                    set = set.unsafeActionProtection(unsafeActionProtection);
                }
                if (usedInDistributedInfobase != null) {
                    set = set.usedInDistributedInfobase(usedInDistributedInfobase);
                }
                if (securityProfile != null) {
                    set = set.securityProfile(securityProfile);
                }
                if (scope != null) {
                    set = set.scope("data-separation".equalsIgnoreCase(scope)
                            ? ExtensionScope.DATA_SEPARATION : ExtensionScope.INFOBASE);
                }
                set.exec(Duration.ofMinutes(10));
                r.applied = true;
                r.changed.addAll(wanted);
                r.extensions.clear();
                for (IExtensionProperties p : s.extensions().properties().get()
                        .extension(name.trim()).exec(Duration.ofMinutes(10))) {
                    r.extensions.add(describe(p));
                }
                r.message = "set " + String.join(", ", wanted) + " on " + name;
                return r;
            });
        } catch (Exception ex) {
            dropSession(agent, ex);
            r.ok = false;
            r.applied = false;
            r.message = "the agent could not set the properties: " + describe(ex);
        } finally {
            agent.lock.unlock();
        }
        return r;
    }

    /**
     * Apply the database configuration - the step that makes running sessions execute the new code.
     *
     * <p>Dry-run by default, and the dry-run is the real thing: it starts the same operation and
     * refuses the confirmation, so it reports exactly what would be applied.
     *
     * @param sessionTermination {@code disable} (default), {@code prompt} or {@code force} - what to do
     *                           when an exclusive lock is needed and sessions hold the infobase. This
     *                           is the whole "deny sessions, kick everyone out, apply, allow again"
     *                           procedure in one option, and {@code force} really does end other
     *                           people's sessions. It does NOT cover the questions the platform asks
     *                           on its own - those go to {@code answer}.
     * @param answer             which option to give when the platform stops and asks (the value or
     *                           the label it offered). Left out, the question is reported with its
     *                           options and nothing is answered: one of them can end other users'
     *                           sessions and another applies the change dynamically, and that is not
     *                           a choice this code may make for the caller.
     */
    public UpdateResult updateDatabaseConfiguration(String infobase, String extension,
            String sessionTermination, String terminationMessage, String user, String password,
            String platformVersion, String answer, boolean apply) {
        UpdateResult r = new UpdateResult();
        r.infobase = infobase;
        r.extension = extension;
        r.sessionTermination = sessionTermination == null ? "disable" : sessionTermination.toLowerCase();
        Ensured ensured = ensure(infobase, user, password, platformVersion);
        if (ensured.agent == null) {
            r.message = ensured.problem;
            return r;
        }
        Agent agent = ensured.agent;
        r.platform = agent.platformVersion;
        r.plan = "Update the database configuration of " + agent.infobase
                + (extension == null ? "" : ", extension " + extension)
                + " (sessionTermination=" + r.sessionTermination + ")";

        r.answer = (answer == null || answer.isBlank()) ? null : answer.trim();
        // Taken here, in the thread of the call: the confirmation below may come from a thread of the
        // SSH client, where the job of this call is not known.
        io.github.keyfire.edtbridge.core.Jobs.Context job = io.github.keyfire.edtbridge.core.Jobs.context();
        agent.lock.lock();
        if (apply && job.cancelRequested()) {
            agent.lock.unlock();
            r.message = "the job was cancelled before the database update started; nothing was changed in "
                    + agent.infobase;
            return r;
        }
        agent.answer = r.answer;
        agent.question = null;
        agent.questionOptions = List.of();
        agent.answered = false;
        try {
            return withSession(agent, s -> {
                List<String> collected = new ArrayList<>();
                boolean[] refused = {false};
                boolean[] stopped = {false};
                // A real apply may move the configuration generation itself. Read it on both sides,
                // so the record of the last load can follow that move - and only that one.
                boolean tracked = apply && (extension == null || extension.isBlank());
                String generationBefore = tracked ? generationId(s) : null;
                var step = s.configure().updateDatabaseConfiguration();
                if (extension != null && !extension.isBlank()) {
                    step = step.extension(extension.trim());
                }
                step = step.onInfobaseLockError(termination(r.sessionTermination));
                List<IDbStructureChange> result = null;
                try {
                    job.stage(apply ? "updating the database configuration" : "planning the database configuration update");
                    result = step.onConfirm(changes -> {
                        for (IDbStructureChange c : changes) {
                            collected.add("[" + c.getType() + "] " + c.getMessage());
                        }
                        // A cancel that comes before the confirmation refuses it, and a refused
                        // confirmation leaves the infobase as it was.
                        stopped[0] = apply && job.cancelRequested();
                        refused[0] = !apply || stopped[0];
                        return apply && !stopped[0];
                    }).exec(Duration.ofHours(2));
                } catch (Exception cancelled) {
                    // A dry-run ends by refusing the confirmation, and the client reports that by
                    // throwing - expected here, and only here.
                    if (!refused[0]) {
                        throw cancelled;
                    }
                }
                if (result != null) {
                    for (IDbStructureChange c : result) {
                        String line = "[" + c.getType() + "] " + c.getMessage();
                        if (!collected.contains(line)) {
                            collected.add(line);
                        }
                    }
                }
                r.changes.clear();  // a retried first attempt must not double the list
                r.changes.addAll(collected);
                r.ok = true;
                r.applied = apply && !stopped[0];
                if (stopped[0]) {
                    r.ok = false;
                    r.message = "the job was cancelled at the confirmation of " + collected.size()
                            + " structure change(s); the DATABASE configuration was NOT updated";
                    return r;
                }
                if (apply) {
                    job.applied("the database configuration of " + agent.infobase + " is updated");
                }
                if (!apply) {
                    r.message = collected.isEmpty()
                            ? "dry-run: nothing to apply - the database configuration is already up to date"
                            : "dry-run: " + collected.size() + " structure change(s) would be applied. "
                              + "Re-call with apply=true.";
                } else {
                    r.message = collected.isEmpty()
                            ? "nothing to apply - the database configuration was already up to date"
                            : "applied " + collected.size() + " structure change(s)";
                }
                if (tracked) {
                    carrySnapshot(agent, generationBefore, generationIdAfter(s));
                }
                return r;
            });
        } catch (Exception ex) {
            dropSession(agent, ex);
            r.ok = false;
            r.applied = false;
            // A question that nobody answered is the likely cause, and the raw exception hides it.
            // Report what was asked instead: that is the whole difference between "it failed" and
            // "here is the decision waiting for you".
            if (agent.question != null) {
                r.question = agent.question;
                r.questionOptions.addAll(agent.questionOptions);
                if (agent.answered) {
                    // The choice DID reach the platform. Blaming the answer here would be a lie the
                    // reader cannot check, and it hides the platform's own error.
                    r.message = QuestionChoice.answeredAndFailed(r.answer, describe(ex));
                } else if (r.answer == null) {
                    r.message = QuestionChoice.report(agent.question, agent.questionOptions);
                } else {
                    r.message = QuestionChoice.notOffered(r.answer, agent.questionOptions);
                }
            } else {
                r.message = "the update failed: " + describe(ex);
            }
        } finally {
            agent.answer = null;
            agent.answered = false;
            agent.lock.unlock();
        }
        return r;
    }

    /**
     * Remove an extension from the infobase - the last step of the lifecycle the bridge could not do,
     * so cleaning up after itself meant hand-writing a client against the agent.
     *
     * <p>Destructive and irreversible from here: the extension's own configuration lives in the
     * infobase, not in the project, so deleting it there is not something a rebuild undoes. Hence the
     * same shape the other destructive tools have - {@code apply} is not enough on its own,
     * {@code force} has to say it out loud - and a dry-run that first proves the extension is really
     * there and reports what it is.
     */
    public ExtensionsResult deleteExtension(String infobase, String name, String user, String password,
            String platformVersion, boolean updateDatabaseConfig, boolean apply, boolean force) {
        ExtensionsResult r = new ExtensionsResult();
        r.infobase = infobase;
        r.name = name;
        if (name == null || name.isBlank()) {
            r.message = "an extension name is required";
            return r;
        }
        Ensured ensured = ensure(infobase, user, password, platformVersion);
        if (ensured.agent == null) {
            r.message = ensured.problem;
            return r;
        }
        Agent agent = ensured.agent;
        r.platform = agent.platformVersion;
        r.plan = "Delete extension " + name.trim() + " from " + agent.infobase
                + (updateDatabaseConfig ? ", then apply the database configuration" : "");

        agent.lock.lock();
        try {
            ExtensionsResult done = withSession(agent, s -> {
                r.extensions.clear();  // a retried first attempt must not double the list
                List<IExtensionProperties> before;
                try {
                    before = s.extensions().properties().get()
                            .extension(name.trim()).exec(Duration.ofMinutes(10));
                } catch (Exception notThere) {
                    String cause = GatewaySupport.describeCause(notThere);
                    if (!cause.contains("не найдено") && !cause.contains("is not found")) {
                        throw notThere;
                    }
                    r.message = "no extension named " + name.trim() + " in " + agent.infobase
                            + " - edt_extension_properties lists what is there";
                    return r;
                }
                for (IExtensionProperties p : before) {
                    // Match the name rather than trust a non-empty answer: asking about an extension
                    // that is not there comes back as a record with an EMPTY name, and taking that
                    // for a hit turns a clear "no such extension" into the platform's own confusing
                    // reply about an extension named ''.
                    if (name.trim().equalsIgnoreCase(p.getName())) {
                        r.extensions.add(describe(p));
                    }
                }
                if (r.extensions.isEmpty()) {
                    r.message = "no extension named " + name.trim() + " in " + agent.infobase
                            + " - edt_extension_properties lists what is there";
                    return r;
                }
                r.ok = true;
                if (!apply || !force) {
                    r.message = "dry-run: nothing deleted. Deleting an extension cannot be undone "
                            + "from here - re-call with apply=true AND force=true.";
                    return r;
                }
                s.extensions().delete().extension(name.trim()).exec(Duration.ofMinutes(30));
                r.applied = true;
                r.changed.add("deleted");
                r.message = "extension " + name.trim() + " deleted from " + agent.infobase;
                return r;
            });
            if (!done.applied) {
                return done;
            }
        } catch (Exception ex) {
            dropSession(agent, ex);
            r.ok = false;
            r.applied = false;
            r.message = "the deletion failed: " + describe(ex);
            return r;
        } finally {
            agent.lock.unlock();
        }

        if (updateDatabaseConfig) {
            UpdateResult update = updateDatabaseConfiguration(infobase, null, null, null, user, password,
                    platformVersion, null, true);
            r.message = r.message + "; " + update.message;
            r.ok = update.ok;
        }
        return r;
    }

    /** Loading an EDT project into an infobase through the agent. */
    public static final class LoadProjectResult {
        public boolean ok;
        public boolean applied;
        public String project;
        public String infobase;
        public String platform;
        public String extension;          // set when the project is loaded as an extension
        public final List<String> issues = new ArrayList<>();
        public boolean databaseConfigUpdated;
        public final List<String> databaseChanges = new ArrayList<>();
        public String plan;
        public String message;
        /** A platform question the database-configuration step stopped on, if any. */
        public String question;
        public final List<String> questionOptions = new ArrayList<>();
        /** full, partial or skipped: how much of the export went into the infobase, and why. */
        public String loadMode;
        public String loadReason;
        /** Files in the export, and how many of them a partial load sent; -1 when not counted. */
        public int totalFiles = -1;
        public int changedFiles = -1;
        /** The first of the files a partial load sent. */
        public final List<String> changedSample = new ArrayList<>();
        public long exportMillis = -1;
        public long loadMillis = -1;
        /** The infobase's configuration generation id before and after the load, when known. */
        public String generationBefore;
        public String generationAfter;
        /**
         * Where the record of the last load is kept, and what became of it in this call: found or not
         * before the load, kept or not after it. A record that silently fails to be kept turns every
         * later load into a full one with nothing saying why.
         */
        public String loadRecord;
        public String loadRecordState;
        /**
         * Set when a lost infobase connection made the load run a second time, with how far the first
         * attempt had got. Only the last attempt is reported otherwise, and a repeat that nobody sees
         * is exactly how a record of the last load once went missing without a trace.
         */
        public String loadRepeated;
    }

    /** How many of the files a partial load sent are named in its result. */
    private static final int CHANGED_SAMPLE = 20;

    /**
     * Load an EDT project into an infobase and, unless told otherwise, apply it to the database.
     *
     * <p>This is the path EDT's own synchronization cannot take against an infobase that authenticates
     * its users - there is no way to give it credentials from outside its UI. Here the project is
     * exported to designer XML in-process (the same export factory the extension build uses) and handed
     * to the agent's {@code config load-config-from-files}, which loads XML straight into the infobase.
     * No throwaway base and no {@code .cf} in between, which is what makes it usable for a configuration
     * with a million objects.
     *
     * <p>The export goes directly into the agent's own directory: file arguments are sandboxed to
     * {@code /AgentBaseDir}, and each SSH user gets a subdirectory of its own there - the platform
     * resolves which one.
     *
     * <p>Loading changes the MAIN configuration only. Sessions execute the DATABASE configuration, so
     * {@code updateDatabaseConfig} (on by default) applies it afterwards - leaving it off is how a
     * caller ends up with an infobase that holds the new code and runs the old.
     *
     * <p>The configuration is loaded file by file when that is provably safe. The export is whole every
     * time, but only the files that differ from the last load's export reach the infobase
     * ({@code --partial --list-file}): a change of one module costs that module, not minutes of the whole
     * configuration. What counts as provably safe, and why every doubt ends in a full load, is in
     * {@link LoadPlan}; {@code fullLoad} skips the comparison. An extension is always loaded whole.
     */
    public LoadProjectResult loadProject(String projectName, String infobase, String extension,
            String sessionTermination, String user, String password, String platformVersion,
            String answer, boolean updateDatabaseConfig, boolean fullLoad, boolean apply) {
        LoadProjectResult r = new LoadProjectResult();
        r.project = projectName;
        r.infobase = infobase;
        org.eclipse.core.resources.IProject p = org.eclipse.core.resources.ResourcesPlugin.getWorkspace()
                .getRoot().getProject(projectName == null ? "" : projectName);
        if (projectName == null || !p.exists() || !p.isOpen()) {
            r.message = "project not found or closed: " + projectName;
            return r;
        }
        ProjectRoot root = configurationRoot(p);
        if (root.problem != null) {
            r.message = root.problem;
            return r;
        }
        r.extension = (extension != null && !extension.isBlank()) ? extension.trim()
                : (root.adopted ? root.name : null);

        // Named no infobase, take the project's own - what the tool's description promises and what
        // the EDT synchronization route has always done. Without this the agent route answered a
        // perfectly well-formed call with "an infobase name, uuid or address is required".
        if (infobase == null || infobase.isBlank()) {
            infobase = platform.associatedInfobase(p);
            if (infobase == null) {
                r.message = "the project has no associated infobase - pass the infobase name or uuid "
                        + "(see edt_infobases)";
                return r;
            }
        }
        r.infobase = infobase;

        Ensured ensured = ensure(infobase, user, password, platformVersion);
        if (ensured.agent == null) {
            r.message = ensured.problem;
            return r;
        }
        Agent agent = ensured.agent;
        r.platform = agent.platformVersion;
        r.plan = "Export " + projectName + " to designer XML, load it into " + agent.infobase
                + (r.extension == null ? " as the configuration" : " as extension " + r.extension)
                + (r.extension == null && !fullLoad
                        ? " - only the files changed since this bridge's last load when that is provably "
                          + "safe, otherwise all of it"
                        : "")
                + (updateDatabaseConfig ? ", then apply the database configuration" : "");
        if (!apply) {
            r.ok = true;
            r.message = "dry-run: nothing exported and nothing loaded. Re-call with apply=true.";
            return r;
        }

        agent.lock.lock();
        try {
            String[] stage = {null};
            ExtensionLoadOutcome outcome = withSession(agent, session -> {
                // withSession runs the body a second time only when the infobase connection was lost.
                if (stage[0] != null) {
                    r.loadRepeated = "the infobase connection was lost while " + stage[0]
                            + "; the agent reconnected and the load ran again from the start";
                }
                stage[0] = "starting";
                // A retried first attempt starts over: what the first one found no longer holds.
                r.loadMode = null;
                r.loadReason = null;
                r.changedFiles = -1;
                r.changedSample.clear();
                r.loadRecord = null;
                r.loadRecordState = null;
                // The agent gives each SSH user a subdirectory of its own inside /AgentBaseDir, and
                // only the platform knows the layout - it asks the agent for its version and reads
                // agentbasedir.json. Note the overload: the first argument of the two-argument form
                // is the VERSION, not the user, and passing a user name there dies in version
                // parsing.
                Path userDir = com._1c.g5.designer.ssh.client.integration.UserDirectoryProvider
                        .get(session, Path.of(agent.baseDir), agent.user);
                String name = "edtbridge-load-" + java.util.UUID.randomUUID();
                // The generation is read first: a lost connection then fails the attempt before the
                // export is spent and before anything is decided on it.
                Path snapshot = r.extension == null ? snapshotFile(agent) : null;
                if (snapshot != null) {
                    stage[0] = "reading the infobase's configuration generation";
                    r.generationBefore = generationId(session);
                }
                stage[0] = "exporting the project";
                io.github.keyfire.edtbridge.core.Jobs.stage("exporting the project to designer XML");
                Path exportDir = userDir.resolve(name);
                Files.createDirectories(exportDir);
                try {
                    long exportStarted = System.nanoTime();
                    com.google.inject.Injector injector = GatewaySupport.exportInjector();
                    if (injector == null) {
                        r.message = "export injector unavailable (com._1c.g5.v8.dt.export not loaded)";
                        return ExtensionLoadOutcome.FAILED;
                    }
                    com._1c.g5.v8.dt.export.IExportOperationFactory factory =
                            injector.getInstance(com._1c.g5.v8.dt.export.IExportOperationFactory.class);
                    org.eclipse.core.runtime.IStatus exported = factory
                            .createExportOperation(exportDir, GatewaySupport.projectVersion(p), root.object)
                            .run(JobProgressMonitor.create());
                    if (exported != null
                            && exported.getSeverity() == org.eclipse.core.runtime.IStatus.ERROR) {
                        r.message = "export to designer XML failed: " + exported.getMessage();
                        return ExtensionLoadOutcome.FAILED;
                    }
                    // An empty spreadsheet template exports as a byte order mark alone, which the load
                    // refuses; it gets the empty document DESIGNER writes itself.
                    BlankTemplates.fill(exportDir);

                    r.exportMillis = millisSince(exportStarted);
                    // The export does not stop on a cancel of its own (seen on a whole UNF load: it ran to
                    // the end, and the load after it took six minutes more). Nothing has reached the
                    // infobase yet, so this is the last point where a cancel costs nothing.
                    if (io.github.keyfire.edtbridge.core.Jobs.cancelRequested()) {
                        r.message = "the job was cancelled during the export to designer XML; nothing was loaded "
                                + "into " + agent.infobase;
                        return ExtensionLoadOutcome.FAILED;
                    }

                    // Which files to send. The export is whole every time; it is compared with the
                    // record of the last load, and LoadPlan decides when sending only the difference
                    // is safe.
                    LoadSnapshot export = LoadSnapshot.of(exportDir);
                    export.target = LoadSnapshot.target(agent.connectionString, r.extension);
                    export.platformVersion = agent.platformVersion;
                    LoadPlan plan;
                    if (r.extension != null) {
                        plan = LoadPlan.full("an extension is loaded whole - only the configuration is "
                                + "loaded file by file", export.files.size());
                    } else if (snapshot == null) {
                        plan = LoadPlan.full("the workspace has no state location to keep the record of a "
                                + "load in", export.files.size());
                    } else {
                        r.loadRecord = snapshot.toString();
                        boolean present = Files.isRegularFile(snapshot);
                        LoadSnapshot previous = present ? LoadSnapshot.read(snapshot) : null;
                        if (present && previous == null) {
                            r.loadRecordState = "unreadable before the load";
                            plan = LoadPlan.full("the record of the earlier load is there but cannot be read "
                                    + "as one", export.files.size());
                        } else {
                            r.loadRecordState = present ? "read before the load" : "none before the load";
                            plan = LoadPlan.decide(previous, export, r.generationBefore, fullLoad);
                        }
                    }
                    r.totalFiles = plan.total;
                    r.loadReason = plan.reason;
                    if (plan.mode == LoadPlan.Mode.SKIP) {
                        r.loadRecordState += "; nothing was loaded, so it stands as it was";
                        r.loadMode = "skipped";
                        r.issues.clear();
                        r.ok = true;
                        r.message = "nothing to load into " + agent.infobase + ": " + plan.reason;
                        return ExtensionLoadOutcome.LOADED;
                    }
                    // The old record stays until a new one replaces it. Should this load not go
                    // through, the platform rolls it back and the record still describes the infobase;
                    // should it go through and no new record follow - the process killed, the record
                    // not writable - the load has moved the generation, and the old record no longer
                    // matches. Deleting it up front bought nothing on top of that, and a lost
                    // connection right after the deletion made the repeated attempt find no record.
                    stage[0] = "loading";
                    io.github.keyfire.edtbridge.core.Jobs.stage("loading into " + agent.infobase);
                    long loadStarted = System.nanoTime();
                    List<com._1c.g5.designer.ssh.client.operation.ILoadIssue> issues = null;
                    if (plan.mode == LoadPlan.Mode.PARTIAL) {
                        try {
                            issues = loadPartial(session, userDir, name, plan.changed);
                            r.loadMode = "partial";
                            r.changedFiles = plan.changed.size();
                            plan.changed.stream().limit(CHANGED_SAMPLE).forEach(r.changedSample::add);
                        } catch (Exception partialFailed) {
                            if (connectionLost(partialFailed)) {
                                throw partialFailed;
                            }
                            // A failed partial load rolls the main configuration back to the last saved
                            // one (Developer guide 2.17.5.3.1), so a full load now starts from known
                            // ground.
                            r.loadReason = "the partial load of " + plan.changed.size() + " file(s) failed ("
                                    + describe(partialFailed) + "); the platform rolled it back, and the "
                                    + "configuration was loaded whole";
                        }
                    }
                    if (r.loadMode == null) {
                        var load = session.configure().importXmlToInfobase(Path.of(name));
                        if (r.extension != null) {
                            load = load.extension(r.extension);
                        }
                        issues = load.exec(Duration.ofHours(4));
                        r.loadMode = "full";
                    }
                    r.loadMillis = millisSince(loadStarted);
                    r.issues.clear();  // a retried first attempt must not double the list
                    if (issues != null) {
                        for (com._1c.g5.designer.ssh.client.operation.ILoadIssue issue : issues) {
                            r.issues.add("[" + issue.getLevel() + "] " + issue.getMessage());
                        }
                    }
                    r.ok = true;
                    r.applied = true;
                    io.github.keyfire.edtbridge.core.Jobs.applied((r.extension == null
                            ? "the configuration" : "the extension " + r.extension)
                            + " is loaded into " + agent.infobase);
                    r.message = ("partial".equals(r.loadMode)
                                    ? "loaded " + r.changedFiles + " changed file(s) of " + r.totalFiles
                                      + " into "
                                    : "loaded into ")
                            + agent.infobase
                            + (r.issues.isEmpty() ? "" : " with " + r.issues.size() + " issue(s)");

                    // What the infobase holds now, and the generation the load left it at. Without a
                    // new record the next load is whole - slower, never wrong - but the caller is told.
                    if (snapshot != null) {
                        stage[0] = "reading the generation the load left";
                        r.generationAfter = generationIdAfter(session);
                        if (r.generationAfter == null) {
                            r.loadRecordState += "; not written after the load: the infobase's "
                                    + "configuration generation could not be read, so the next load is whole";
                        } else {
                            export.generation = r.generationAfter;
                            try {
                                export.write(snapshot);
                                r.loadRecordState += "; kept after the load";
                            } catch (IOException notKept) {
                                r.loadRecordState += "; NOT written after the load ("
                                        + notKept.getClass().getSimpleName() + ": " + notKept.getMessage()
                                        + "), so the next load is whole";
                            }
                        }
                    }
                    return ExtensionLoadOutcome.LOADED;
                } finally {
                    IbcmdGateway.deleteRecursively(exportDir);
                }
            });
            if (outcome == ExtensionLoadOutcome.FAILED) {
                return r;
            }
        } catch (Exception ex) {
            dropSession(agent, ex);
            r.message = "the load failed: " + describe(ex);
            return r;
        } finally {
            agent.lock.unlock();
        }

        if (updateDatabaseConfig && io.github.keyfire.edtbridge.core.Jobs.cancelRequested()) {
            // A cancel between the two steps: the load stays, the database update is not started.
            r.message = r.message + "; the job was cancelled after the load, so the DATABASE configuration "
                    + "was NOT updated - edt_update_database_config applies it later";
            return r;
        }
        if (updateDatabaseConfig) {
            io.github.keyfire.edtbridge.core.Jobs.stage("updating the database configuration of " + infobase);
            UpdateResult update = updateDatabaseConfiguration(infobase, r.extension, sessionTermination,
                    null, user, password, platformVersion, answer, true);
            r.databaseConfigUpdated = update.applied;
            r.question = update.question;
            r.questionOptions.addAll(update.questionOptions);
            r.databaseChanges.addAll(update.changes);
            r.message = r.message + "; " + update.message;
            r.ok = update.ok;
        } else {
            r.message = r.message + ". The DATABASE configuration was NOT applied - sessions still run "
                    + "the previous code until edt_update_database_config is called.";
        }
        return r;
    }

    /** The project's Configuration root, and whether it is an extension (an adopted configuration). */
    private static final class ProjectRoot {
        org.eclipse.emf.ecore.EObject object;
        String name;
        boolean adopted;
        String problem;
    }

    private static ProjectRoot configurationRoot(org.eclipse.core.resources.IProject p) {
        ProjectRoot r = new ProjectRoot();
        com._1c.g5.v8.dt.core.platform.IBmModelManager mm =
                com._1c.g5.wiring.ServiceAccess.get(com._1c.g5.v8.dt.core.platform.IBmModelManager.class);
        com._1c.g5.v8.bm.integration.IBmModel model = (mm == null) ? null : mm.getModel(p);
        if (model == null) {
            r.problem = "no BM model for project: " + p.getName();
            return r;
        }
        model.executeReadonlyTask(
                new com._1c.g5.v8.bm.integration.AbstractBmTask<Object>("edt-bridge.loadProject.root") {
                    @Override
                    public Object execute(com._1c.g5.v8.bm.core.IBmTransaction tx,
                            org.eclipse.core.runtime.IProgressMonitor monitor) {
                        Object cfg = tx.getTopObjectByFqn("Configuration");
                        if (cfg instanceof com._1c.g5.v8.dt.metadata.mdclass.Configuration) {
                            com._1c.g5.v8.dt.metadata.mdclass.Configuration conf =
                                    (com._1c.g5.v8.dt.metadata.mdclass.Configuration) cfg;
                            r.object = conf;
                            r.name = conf.getName();
                            r.adopted = conf.getObjectBelonging() != null
                                    && "Adopted".equalsIgnoreCase(conf.getObjectBelonging().getName());
                        }
                        return null;
                    }
                });
        if (r.object == null) {
            r.problem = "no Configuration root in project " + p.getName();
        }
        return r;
    }

    // ── plumbing ────────────────────────────────────────────────────────────────────────────────

    /**
     * The agent's live SSH session, opened once and kept.
     *
     * <p>Not a per-call connection, and that is not an optimisation. A designer session takes the
     * infobase's CONFIGURATION LOCK, and closing the SSH session gives it up - on a clustered infobase
     * the release is not instant, so the next call's {@code connect-ib} fails with "Ошибка блокировки
     * информационной базы для конфигурирования". Holding one session for the life of the agent is also
     * how the production CI drives it.
     */
    private static IDesignerSession session(Agent agent) throws Exception {
        return session(agent, CONNECT_ATTEMPTS);
    }

    /**
     * The same session, with a caller-set budget for OPENING one.
     *
     * <p>The fifteen attempts above are for an agent that has just been started and is still coming
     * up. A stop is the opposite case and says so with a budget of its own - see {@link AgentStop}.
     * A budget of nothing is not a budget: a caller that has decided against connecting at all must
     * not call this, and saying so here beats the bare failure the loop would give it.
     */
    private static IDesignerSession session(Agent agent, int connectAttempts) throws Exception {
        if (agent.session != null) {
            return agent.session;
        }
        if (connectAttempts < 1) {
            throw new IllegalArgumentException("opening a session needs at least one attempt");
        }
        Exception last = null;
        for (int attempt = 0; attempt < connectAttempts; attempt++) {
            DesignerClient client = new DesignerClient();
            client.setTimeout(120_000);
            try {
                client.connect("127.0.0.1", agent.port, agent.user, agent.password);
                IDesignerSession session = client.openSession();
                // Every session gets it, not just the DB update: an unanswered question kills
                // whatever operation is running, and until now it did so without saying what was
                // asked. The handler answers only what the caller named and otherwise declines,
                // which fails the operation exactly as before - but with the question in hand.
                session.setAbstractQuestionHandler(q -> {
                    List<String> options = new ArrayList<>();
                    for (com._1c.g5.designer.ssh.client.QuestionAnswer a : q.getAnswers()) {
                        options.add(QuestionChoice.option(a.getAnswer(), a.getLabel(),
                                a.isDefaultAnswer()));
                    }
                    agent.question = q.getMessage();
                    agent.questionOptions = options;
                    for (com._1c.g5.designer.ssh.client.QuestionAnswer a : q.getAnswers()) {
                        if (QuestionChoice.matches(a.getAnswer(), a.getLabel(), agent.answer)) {
                            agent.answered = true;
                            return java.util.Optional.of(a);
                        }
                    }
                    return java.util.Optional.empty();
                });
                if (!agent.infobaseConnected) {
                    // Only ONCE per agent: the infobase connection outlives the SSH session, and
                    // asking a second time is refused with "Ошибка блокировки информационной базы для
                    // конфигурирования" - the agent's own configuration lock, seen as a rejection.
                    // Which is also how we recognise that it IS already connected, so that refusal is
                    // not an error here: note it and reconnect without asking again. (If the lock were
                    // somebody else's, the first real operation says so plainly.)
                    Set<String> before = designerSessionIds(agent);
                    try {
                        session.common().connectInfobase().exec(Duration.ofHours(1));
                        agent.infobaseConnected = true;
                        rememberOwnSession(agent, before);
                    } catch (Exception refused) {
                        if (!alreadyConnected(refused)) {
                            throw refused;
                        }
                        agent.infobaseConnected = true;
                        closeQuietly(client, session);
                        continue;
                    }
                }
                agent.client = client;
                agent.session = session;
                return session;
            } catch (com._1c.g5.designer.ssh.client.AuthenticationException refused) {
                closeQuietly(client, null);
                throw authRefused(agent, refused);
            } catch (Exception notReadyYet) {
                // An open TCP port is not a ready SSH server: right after the agent binds, a
                // connection is accepted and then dropped, and that surfaces as a
                // DesignerClientException with neither message nor cause. Retrying tells the two apart.
                last = notReadyYet;
                closeQuietly(client, null);
                Thread.sleep(1000);
            }
        }
        throw last;
    }

    /**
     * Give up the cached session after a failure. When the agent says the infobase connection is gone,
     * forget that too - the connection belongs to the process and the process can lose it, so believing
     * our own flag over the agent leaves every later call failing with "Соединение с информационной
     * базой не установлено".
     */
    private static void dropSession(Agent agent, Exception cause) {
        if (cause != null && io.github.keyfire.edtbridge.core.PlatformMessages
                .isNotConnectedReply(GatewaySupport.describeCause(cause))) {
            agent.infobaseConnected = false;
        }
        dropSession(agent);
    }

    /** The agent refusing a second connect-ib because it already holds the infobase. */
    private static boolean alreadyConnected(Exception ex) {
        return io.github.keyfire.edtbridge.core.PlatformMessages
                .isAlreadyConnectedReply(GatewaySupport.describeCause(ex));
    }

    /** Give up the cached session so the next call reconnects instead of reusing a broken one. */
    private static void dropSession(Agent agent) {
        closeQuietly(agent.client, agent.session);
        agent.client = null;
        agent.session = null;
    }

    private static void closeQuietly(DesignerClient client, IDesignerSession session) {
        if (session != null) {
            try {
                session.close();
            } catch (Exception ignored) {
                // the client is going away anyway
            }
        }
        if (client != null) {
            try {
                client.disconnect();
            } catch (Exception ignored) {
                // ditto
            }
        }
    }

    /**
     * What went wrong, including the throwing frame. The SSH client is fond of exceptions with no
     * message and no cause, and a bare class name is not a diagnosis.
     */
    private static String describe(Exception ex) {
        String base = GatewaySupport.describeCause(ex);
        StackTraceElement[] frames = ex.getStackTrace();
        return frames.length == 0 ? base : base + " at " + frames[0];
    }

    /**
     * Load only the listed files ({@code --partial --list-file}). The list is written beside the export
     * directory, in the agent's user directory: file arguments are resolved against it and absolute
     * paths are not accepted (Administrator guide 4.7.6.7). Its lines are relative to the export.
     */
    private static List<com._1c.g5.designer.ssh.client.operation.ILoadIssue> loadPartial(
            IDesignerSession session, Path userDir, String dirName, List<String> files) throws Exception {
        String listName = dirName + ".list";
        Path list = userDir.resolve(listName);
        Files.writeString(list, LoadPlan.listFile(files, java.io.File.separatorChar), StandardCharsets.UTF_8);
        try {
            return session.configure().importXmlToInfobase(Path.of(dirName))
                    .partial()
                    .listFile(Path.of(listName))
                    .exec(Duration.ofHours(4));
        } finally {
            Files.deleteIfExists(list);
        }
    }

    /**
     * The infobase's configuration generation id (the agent's {@code config generation-id}), or null
     * when it cannot be had. It is only ever compared for equality: the platform changes it on every
     * change of the configuration (Administrator guide 7.4.4, {@code /GetConfigGenerationID}). Null makes
     * the next plan a full load, which is the safe direction.
     *
     * <p>A lost infobase connection is thrown rather than turned into null. It is not an unknown
     * generation: withSession reconnects and runs the operation again, and nothing gets decided on a
     * guess in between. Read this way only BEFORE the work - see {@link #generationIdAfter}.
     */
    private static String generationId(IDesignerSession session) throws Exception {
        try {
            String id = session.configure().retrieveGenerationId().exec(Duration.ofMinutes(5));
            return id == null || id.isBlank() ? null : id.trim();
        } catch (Exception failed) {
            if (connectionLost(failed)) {
                throw failed;
            }
            return null;
        }
    }

    /**
     * The generation once the work is done. Nothing is thrown from here: a repeat at this point would
     * run the finished work a second time, while an unknown generation only makes the next load whole.
     */
    private static String generationIdAfter(IDesignerSession session) {
        try {
            return generationId(session);
        } catch (Exception lost) {
            return null;
        }
    }

    /**
     * After the database configuration was applied: when the record of the last load still names the
     * generation the infobase had right before the apply, the apply is what moved it, and the record
     * follows. In any other case the record stays as it is, and the next load sees the mismatch and
     * loads whole.
     */
    private static void carrySnapshot(Agent agent, String before, String after) {
        if (before == null || after == null || before.equals(after)) {
            return;
        }
        Path file = snapshotFile(agent);
        LoadSnapshot s = LoadSnapshot.read(file);
        if (s == null || !before.equals(s.generation)) {
            return;
        }
        s.generation = after;
        try {
            s.write(file);
        } catch (IOException notKept) {
            // The record keeps the old generation, which no longer matches: the next load is whole.
        }
    }

    /** Where the record of the last load of the configuration into this agent's infobase is kept. */
    private static Path snapshotFile(Agent agent) {
        Path dir = snapshotDir();
        return dir == null
                ? null
                : dir.resolve(LoadSnapshot.fileName(LoadSnapshot.target(agent.connectionString, null)));
    }

    /**
     * The bundle's state location in the workspace metadata. Not the agent's own directory: an agent
     * stops after half an hour of idling and takes its directory with it, and the record of a load has
     * to outlive both the agent and EDT.
     */
    private static Path snapshotDir() {
        try {
            org.osgi.framework.Bundle bundle =
                    org.osgi.framework.FrameworkUtil.getBundle(DesignerAgentGateway.class);
            if (bundle == null) {
                return null;
            }
            Path dir = org.eclipse.core.runtime.Platform.getStateLocation(bundle).toFile().toPath()
                    .resolve("load-snapshots");
            Files.createDirectories(dir);
            return dir;
        } catch (Exception | LinkageError none) {
            return null;
        }
    }

    private static long millisSince(long startNanos) {
        return (System.nanoTime() - startNanos) / 1_000_000;
    }

    /** One operation against the agent's session. */
    private interface SessionAction<T> {
        T run(IDesignerSession session) throws Exception;
    }

    /** How a project load into the infobase ended (the load body reports via the result object). */
    private enum ExtensionLoadOutcome { LOADED, FAILED }

    /**
     * Run the action; when the agent answers "Соединение с информационной базой не установлено",
     * reconnect ONCE and re-run it. A database restructure drops the process's infobase connection
     * as a matter of course (measured: five times in one evening), and that reply is a gate BEFORE
     * the command runs - so the retry repeats nothing. Failing the call instead just moved this
     * very retry to the caller.
     */
    private static <T> T withSession(Agent agent, SessionAction<T> action) throws Exception {
        agent.lastUsedMillis = System.currentTimeMillis();
        try {
            try {
                return action.run(session(agent));
            } catch (Exception first) {
                if (!connectionLost(first)) {
                    throw first;
                }
                dropSession(agent, first);
                return action.run(session(agent));
            }
        } finally {
            // Every infobase operation runs through here exactly once, which makes this the one place
            // to stamp the agent for the idle timeout and to give up a file infobase's agent as soon
            // as the operation is over. Stamped on the way OUT as well: a long operation must not look
            // idle for having started an hour ago.
            agent.lastUsedMillis = System.currentTimeMillis();
            releaseFileInfobaseAgent(agent);
        }
    }

    /** The agent's gate reply for a dropped infobase connection, in either platform language. */
    private static boolean connectionLost(Exception ex) {
        return io.github.keyfire.edtbridge.core.PlatformMessages
                .isNotConnectedReply(GatewaySupport.describeCause(ex));
    }

    /** An agent, or why there is none. */
    private static final class Ensured {
        Agent agent;
        String problem;
    }

    /**
     * Find or start the agent for an infobase. Always through {@link #start}, which returns a
     * running agent as it is - going around it via {@link #lookup} would hand back an agent whose
     * build the caller pinned against, the one thing the pin exists to prevent.
     */
    private Ensured ensure(String infobase, String user, String password, String platformVersion) {
        Ensured e = new Ensured();
        AgentResult started = start(infobase, user, password, platformVersion);
        if (!started.ok || started.agents.isEmpty()) {
            e.problem = started.message;
            return e;
        }
        e.agent = started.agents.get(0);
        return e;
    }

    private Agent lookup(String infobase) {
        if (infobase == null || infobase.isBlank()) {
            return null;
        }
        String connection = resolveAddress(infobase).address;
        if (connection == null) {
            return null;
        }
        Agent agent = AGENTS.get(connection);
        if (agent != null && (agent.process == null || !agent.process.isAlive())) {
            AGENTS.remove(connection, agent);
            return null;
        }
        return agent;
    }

    /** An infobase address and how it was named. */
    private static final class Address {
        String address;
        String label;
        String problem;
    }

    /**
     * Resolve what the caller called an infobase: a name or uuid EDT knows, or an address written out
     * ({@code /Shost\base}, {@code host\base}, a file infobase directory). EDT's list is preferred -
     * it carries the human name - but it is not a gate: a base no project is bound to is absent from it
     * and still perfectly reachable.
     */
    private Address resolveAddress(String infobase) {
        Address a = new Address();
        if (infobase == null || infobase.isBlank()) {
            a.problem = "an infobase name, uuid or address is required";
            return a;
        }
        PlatformGateway.RegisteredInfobase reg = platform.findRegisteredInfobase(infobase);
        if (reg.found) {
            a.address = connectionString(reg);
            a.label = reg.name;
            if (a.address == null) {
                a.problem = "the designer cannot address this infobase (" + reg.kind + "): "
                        + (reg.problem == null ? "unsupported kind" : reg.problem);
            }
            return a;
        }
        a.address = io.github.keyfire.edtbridge.core.DesignerAddress.explicit(infobase);
        a.label = infobase.trim();
        if (a.address == null) {
            a.problem = reg.problem + ". An address also works instead of a name: "
                    + "\"host\\base\" for a server infobase, or the directory of a file one.";
        }
        return a;
    }

    /** How the designer addresses the infobase on its command line. */
    private static String connectionString(PlatformGateway.RegisteredInfobase reg) {
        return io.github.keyfire.edtbridge.core.DesignerAddress.of(
                reg.kind, reg.filePath, reg.server, reg.reference);
    }

    /**
     * A full install carrying the configurator (the thick client executable), picked out of a scan
     * the caller already has - the walk of the install roots costs the same whether one question or
     * two are asked of it, so it is done once per call.
     */
    private static PlatformGateway.DiskPlatform findDesignerInstall(
            List<PlatformGateway.DiskPlatform> scanned, String platformVersion) {
        for (PlatformGateway.DiskPlatform dp : PlatformGateway.admitting(scanned, platformVersion)) {
            if (PlatformGateway.firstExisting(dp.binDir, "1cv8.exe", "1cv8") != null) {
                return dp;
            }
        }
        return null;
    }

    /** The first port nothing is listening on. A busy port kills the agent at startup. */
    private static int freePort() {
        for (int candidate = FIRST_PORT; candidate <= LAST_PORT; candidate++) {
            final int port = candidate;
            boolean taken = AGENTS.values().stream().anyMatch(a -> a.port == port);
            if (taken) {
                continue;
            }
            try (Socket probe = new Socket()) {
                probe.connect(new InetSocketAddress("127.0.0.1", port), 200);
            } catch (IOException nothingThere) {
                return port;
            }
        }
        return -1;
    }

    /** Wait until the agent accepts connections, or until it dies trying. */
    private static boolean awaitPort(int port, Process process) {
        long deadline = System.currentTimeMillis() + START_TIMEOUT_SECONDS * 1000L;
        while (System.currentTimeMillis() < deadline) {
            if (!process.isAlive()) {
                return false;
            }
            try (Socket probe = new Socket()) {
                probe.connect(new InetSocketAddress("127.0.0.1", port), 500);
                return true;
            } catch (IOException notYet) {
                try {
                    Thread.sleep(500);
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    return false;
                }
            }
        }
        return false;
    }

    /**
     * Why the agent refused the SSH login, as far as anything on this machine can say.
     *
     * <p>"Auth fail" is a message about credentials, and the failure it reports need not be about
     * credentials at all: the login authenticates an INFOBASE user, so an agent that never opened
     * the infobase has nobody to check the login against. That is how a foreign configurator holding
     * the configuration lock arrived as a bare {@code AuthenticationException} - the platform did
     * explain itself, in the {@code /Out} log nothing was reading. So the log is read here, the
     * lock refusal in it is named for what it is, and the configurator processes running beside us
     * are listed, since the one holding the lock is among them.
     */
    private static Exception authRefused(Agent agent, Exception refused) {
        String log = (agent.baseDir == null) ? ""
                : readAgentLog(Path.of(agent.baseDir).resolve(AGENT_LOG));
        String cause = io.github.keyfire.edtbridge.core.PlatformMessages.authRefusalCause(log);
        StringBuilder said = new StringBuilder("the agent refused the SSH login");
        if (cause != null) {
            said.append(": ").append(cause);
            String others = configuratorProcesses();
            if (others != null) {
                said.append(". Thick-client processes running now (one of them holds it): ")
                        .append(others);
            }
        } else {
            said.append(". The login here IS the infobase user, so an infobase with users wants "
                    + "its own name and password and one without users wants an empty pair");
        }
        if (!log.isBlank()) {
            // The tail, not the whole file: the log accumulates over the agent's life and the
            // failure being explained is the last thing in it.
            String text = io.github.keyfire.edtbridge.core.PlatformMessages.condense(log);
            if (text.length() > AGENT_LOG_TAIL) {
                text = "(... earlier lines omitted) "
                        + text.substring(text.length() - AGENT_LOG_TAIL);
            }
            said.append(". The agent's own log says: ").append(text);
        }
        // The original exception stays the cause: the SSH client's own type and frame are what a
        // reader compares against the platform's documentation when this diagnosis turns out wrong.
        return new Exception(said.toString(), refused);
    }

    /** How much of the agent's log a refusal quotes. */
    private static final int AGENT_LOG_TAIL = 1500;

    /**
     * Thick-client processes alive on this machine that are not agents of ours, as pid and
     * executable. That is everything the OS will give up about somebody else's process on Windows,
     * where a command line is not readable from outside - so the reader gets the candidates and the
     * builds they run, not a single culprit. Null when there are none.
     */
    private static String configuratorProcesses() {
        Set<Long> ours = new HashSet<>();
        for (Agent a : AGENTS.values()) {
            if (a.pid > 0) {
                ours.add(a.pid);
            }
        }
        List<String> found = configuratorProcessList(ours);
        return found.isEmpty() ? null : String.join("; ", found);
    }

    /** Thick-client processes alive on this machine whose pid is not in {@code ours}. */
    private static List<String> configuratorProcessList(Set<Long> ours) {
        List<String> found = new ArrayList<>();
        for (ProcessHandle handle : ProcessHandle.allProcesses().toList()) {
            if (ours.contains(handle.pid())) {
                continue;
            }
            String command = handle.info().command().orElse("");
            if (command.isEmpty()) {
                continue;
            }
            String file = Path.of(command).getFileName().toString().toLowerCase();
            // The thick client alone - the thin and the server executables share the prefix and
            // neither of them can hold a configuration lock.
            if (file.equals("1cv8.exe") || file.equals("1cv8")) {
                found.add("pid " + handle.pid() + " " + command);
            }
        }
        return found;
    }

    /**
     * The agent reports its own startup failures to the {@code /Out} log and nowhere else - a busy
     * port, for instance, ends as "Фатальная ошибка SSH-сервера: Binding to ...". Written UTF-8 with
     * a byte-order mark.
     */
    private static String readAgentLog(Path log) {
        try {
            if (!Files.exists(log)) {
                return "";
            }
            String text = new String(Files.readAllBytes(log), StandardCharsets.UTF_8);
            return text.replace("﻿", "").strip();
        } catch (IOException unreadable) {
            return "";
        }
    }

    private static com._1c.g5.designer.ssh.client.operation.IUpdateConfigurationStep.SessionTermination
            termination(String mode) {
        if ("force".equals(mode)) {
            return com._1c.g5.designer.ssh.client.operation.IUpdateConfigurationStep
                    .SessionTermination.FORCE;
        }
        if ("prompt".equals(mode)) {
            return com._1c.g5.designer.ssh.client.operation.IUpdateConfigurationStep
                    .SessionTermination.PROMPT;
        }
        return com._1c.g5.designer.ssh.client.operation.IUpdateConfigurationStep
                .SessionTermination.DISABLE;
    }

    private static Map<String, Object> describe(IExtensionProperties p) {
        Map<String, Object> m = new java.util.LinkedHashMap<>();
        m.put("name", p.getName());
        m.put("version", p.getVersion());
        m.put("purpose", String.valueOf(p.getPurpose()));
        m.put("active", p.isActive());
        m.put("safeMode", p.isSafeMode());
        m.put("securityProfile", p.getSecurityProfile());
        m.put("unsafeActionProtection", p.isUnsafeActionProtected());
        m.put("usedInDistributedInfobase", p.isUsedInDistributedInfobase());
        m.put("scope", String.valueOf(p.getScope()));
        m.put("hashSum", p.getHashSum());
        return m;
    }

}
