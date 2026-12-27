"""Detached CLI supervisor: keep stdin open and retain bounded startup diagnostics."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time


OUTPUT_LIMIT = 16 * 1024
DEFAULT_COMMAND_TIMEOUT = 600


def lock_first_byte(handle) -> bool:
    """Lock the first byte of an open file without waiting; False when another process holds it.

    The operating system drops the lock with the process that holds it, however that ends."""
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.lockf(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 0)
    except OSError:
        return False
    return True


def unlock_first_byte(handle) -> None:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.lockf(handle.fileno(), fcntl.LOCK_UN, 1, 0)
    except OSError:
        pass


def lock_held(path: Path) -> bool:
    """Whether another process holds the lock on ``path``. The probe lets go at once."""
    try:
        with open(path, "a+b", buffering=0) as handle:
            if not lock_first_byte(handle):
                return True
            unlock_first_byte(handle)
    except OSError:
        pass
    return False


def supervise(command: list[str], state: Path, output: Path, lock: Path | None = None) -> int:
    def report(values: dict) -> None:
        staged = state.with_suffix(".tmp")
        try:
            staged.write_text(json.dumps(values), encoding="utf-8", newline="")
            for attempt in range(20):
                try:
                    staged.replace(state)
                    return
                except PermissionError:
                    # Windows can temporarily prevent replacing a file opened by the parent.
                    if attempt == 19:
                        return
                    time.sleep(0.05)
        except OSError:
            pass  # Diagnostic-file failures must not replace the CLI's exit code.

    # Held for the whole life of this process: while it is, a headless EDT for the workspace runs
    # or starts, and a wrapper can tell that without a process list.
    holder = None
    if lock is not None:
        try:
            holder = open(lock, "a+b", buffering=0)
        except OSError as exc:
            report({"error": f"cannot open the workspace lock {lock}: {exc}"})
            return 1
        if not lock_first_byte(holder):
            holder.close()
            report({"error": "another headless EDT is already running for this workspace"})
            return 1

    try:
        child = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            bufsize=0, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except OSError as exc:
        report({"error": str(exc)})
        return 1

    def close_input(*_args) -> None:
        try:
            child.stdin.close()
        except OSError:
            pass

    def drain() -> None:
        tail = bytearray()
        try:
            while chunk := os.read(child.stdout.fileno(), 4096):
                tail.extend(chunk)
                del tail[:-OUTPUT_LIMIT]
                try:
                    output.write_bytes(tail)
                except OSError:
                    pass  # Continue draining even if diagnostics cannot be written.
        except OSError:
            pass

    report({"pid": child.pid})
    signal.signal(signal.SIGTERM, close_input)
    reader = threading.Thread(target=drain, daemon=True, name="edt-bridge-output")
    reader.start()
    try:
        try:
            child.stdin.write(b"version\n")
            child.stdin.flush()
        except OSError:
            pass  # A launcher can exit before reading its first command.
        code = child.wait()
        reader.join(timeout=1)
        report({"pid": child.pid, "exitCode": code})
        return code
    finally:
        close_input()
        child.stdout.close()


def kill_process_tree(pid: int) -> None:
    """Terminate a process and all descendants spawned under its group/session."""
    if pid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True, timeout=30, check=False, stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pid, sig)
        except ProcessLookupError:
            return
        except OSError:
            with contextlib.suppress(OSError):
                os.kill(pid, sig)
            return
        if sig == signal.SIGTERM:
            time.sleep(0.5)


def isolate_cli_temp(environment: dict[str, str], temp_dir: Path) -> dict[str, str]:
    """Point Windows TEMP/TMP at a per-launch directory so concurrent 1cedtcli launches
    from different EDT installations (e.g. 2026.2 and 2027.1) do not overwrite each other's
    shared ``%TEMP%\\1cedt.ini`` and ``%TEMP%\\1cedtcli-startup.txt``."""
    if os.name != "nt":
        return environment
    from . import update

    temp_dir.mkdir(parents=True, exist_ok=True)
    isolated = dict(environment)
    isolated[update._env_key(isolated, "TEMP")] = str(temp_dir)
    isolated[update._env_key(isolated, "TMP")] = str(temp_dir)
    return isolated


def run_cli_command(
    cli: Path,
    workspace: Path,
    cli_command: list[str] | tuple[str, ...],
    *,
    timeout: float = DEFAULT_COMMAND_TIMEOUT,
    vmargs: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """Run one non-interactive 1cedtcli command with strict hang guards.

    Protections against the interactive 1cedtcli hang:
    - requires a non-empty `-command` (refuses interactive launches without a command);
    - closes stdin (`subprocess.DEVNULL`) so the CLI can never block on console input;
    - selects a compatible JDK via `update.with_edt_java` and refuses early when no suitable
      Java is available (avoiding an invisible modal Java version dialog);
    - enforces a hard timeout and terminates the whole child process tree on expiry.
    """
    tokens = [str(part) for part in cli_command if str(part)]
    if not tokens or tokens[0].startswith("-"):
        raise ValueError("1cedtcli requires a non-empty -command (interactive mode is not allowed)")
    if timeout <= 0:
        raise ValueError("timeout must be a positive number of seconds")

    cli = Path(cli)
    workspace = Path(workspace)
    from . import update

    base_env = os.environ.copy() if env is None else dict(env)
    environment = update.with_edt_java(base_env, cli.parent)
    problem = update.java_problem(cli.parent, environment)
    if problem:
        return {
            "ok": False,
            "timedOut": False,
            "exitCode": None,
            "timeoutSeconds": timeout,
            "command": tokens,
            "workspace": str(workspace),
            "edtInstall": str(cli.parent),
            "stdout": "",
            "stderr": "",
            "error": problem,
        }

    cli_temp_dir: Path | None = None
    if os.name == "nt":
        cli_temp_dir = Path(tempfile.mkdtemp(prefix="edt-bridge-cli-tmp-"))
        environment = isolate_cli_temp(environment, cli_temp_dir)

    argv = [str(cli), "-data", str(workspace), "-nl", "en_US", "-command", *tokens]
    if vmargs:
        argv += ["-vmargs", *vmargs]
    popen_kwargs = (
        {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt" else {"start_new_session": True}
    )
    try:
        try:
            proc = subprocess.Popen(
                argv,
                cwd=str(cli.parent),
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **popen_kwargs,
            )
        except OSError as exc:
            return {
                "ok": False,
                "timedOut": False,
                "exitCode": None,
                "timeoutSeconds": timeout,
                "command": tokens,
                "workspace": str(workspace),
                "edtInstall": str(cli.parent),
                "stdout": "",
                "stderr": "",
                "error": f"failed to launch {cli.name}: {exc}",
            }

        timed_out = False
        raw_out = b""
        raw_err = b""
        try:
            try:
                raw_out, raw_err = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                kill_process_tree(proc.pid)
                with contextlib.suppress(OSError):
                    proc.kill()
                try:
                    raw_out, raw_err = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    raw_out, raw_err = b"", b""
            except BaseException:
                kill_process_tree(proc.pid)
                with contextlib.suppress(OSError):
                    proc.kill()
                with contextlib.suppress(OSError, subprocess.SubprocessError):
                    proc.wait(timeout=5)
                raise
        finally:
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    with contextlib.suppress(OSError):
                        stream.close()
    finally:
        if cli_temp_dir is not None:
            _remove_tree(cli_temp_dir)

    stdout = (raw_out or b"").decode("utf-8", errors="replace")
    stderr = (raw_err or b"").decode("utf-8", errors="replace")
    exit_code = None if timed_out else proc.returncode
    result = {
        "ok": (not timed_out) and exit_code == 0,
        "timedOut": timed_out,
        "exitCode": exit_code,
        "timeoutSeconds": timeout,
        "command": tokens,
        "workspace": str(workspace),
        "edtInstall": str(cli.parent),
        "stdout": stdout,
        "stderr": stderr,
    }
    if timed_out:
        result["error"] = f"1cedtcli timed out after {timeout} s and its process tree was terminated"
    return result


def build_validate_command(
    output_file: Path,
    *,
    projects: list[str] | None = None,
    project_paths: list[str] | None = None,
) -> list[str]:
    """Build the `validate` command tokens for non-interactive 1cedtcli execution."""
    names = [name for name in (projects or []) if name]
    paths = [path for path in (project_paths or []) if path]
    if not names and not paths:
        raise ValueError("validate requires at least one --project or --project-path")
    tokens = ["validate", "--file", str(output_file)]
    if names:
        tokens += ["--project-name-list", *names]
    if paths:
        tokens += ["--project-list", *paths]
    return tokens


def require_edt_min_version(
    cli: Path,
    min_version: tuple[int, int, int],
    feature: str,
) -> str | None:
    """Return an error when EDT's recorded build is older than ``min_version``; None otherwise.

    When ``config.ini`` carries no recorded build (e.g. a mock or custom layout), returns None so
    the caller proceeds to invoke ``1cedtcli`` directly.
    """
    from . import update

    recorded = update._installed_build(Path(cli).parent)
    if recorded is None:
        return None
    if recorded[0] < min_version:
        wanted = ".".join(map(str, min_version))
        found = ".".join(map(str, recorded[0]))
        return (
            f"{feature} requires 1C:EDT {wanted} or newer, found {found} in {Path(cli).parent}. "
            f"Pass --edt-dir or set EDT_BRIDGE_EDT_DIR to an EDT {wanted}+ installation."
        )
    return None


def build_change_platform_version_command(
    project: str,
    *,
    target_version: str | None = None,
    resume: bool = False,
    discard: bool = False,
    strict_conversion: bool = False,
    change_compatibility_mode: bool = False,
    use_fast_ibcmd: bool = False,
    with_extensions: bool = False,
    extensions: list[str] | tuple[str, ...] | None = None,
) -> list[str]:
    """Build the ``changePlatformVersion`` command tokens for 1cedtcli 2027.1+."""
    name = (project or "").strip()
    if not name:
        raise ValueError("change-platform-version requires --project")
    if resume and discard:
        raise ValueError("--resume and --discard are mutually exclusive")
    target = (target_version or "").strip()
    if not target and not (resume or discard):
        raise ValueError("change-platform-version requires --target-version unless --resume or --discard is set")
    ext_list = [item.strip() for item in (extensions or ()) if item and item.strip()]
    if with_extensions and ext_list:
        raise ValueError("--with-extensions and --extension are mutually exclusive")

    tokens = ["changePlatformVersion", "--project", name]
    if target:
        tokens += ["--target-version", target]
    if resume:
        tokens += ["--resume", "true"]
    if discard:
        tokens += ["--discard", "true"]
    if strict_conversion:
        tokens += ["--strict-conversion", "true"]
    if change_compatibility_mode:
        tokens += ["--change-compatibility-mode", "true"]
    if use_fast_ibcmd:
        tokens += ["--use-fast-ibcmd", "true"]
    if with_extensions:
        tokens += ["--with-extensions", "true"]
    if ext_list:
        tokens += ["--extensions", *ext_list]
    return tokens


def build_clean_refs_command(
    project: str,
    *,
    apply: bool = False,
    verbose: bool = False,
    clean_spreadsheets: bool = False,
) -> list[str]:
    """Build the ``experimental:clean-refs`` command tokens for 1cedtcli 2027.1+.

    Runs with ``--dry-run true`` by default unless ``apply=True`` is requested explicitly.
    """
    name = (project or "").strip()
    if not name:
        raise ValueError("clean-refs requires --project")
    tokens = ["experimental:clean-refs"]
    if not apply:
        tokens += ["--dry-run", "true"]
    if verbose:
        tokens += ["--verbose", "true"]
    if clean_spreadsheets:
        tokens += ["--clean-spreadsheets", "true"]
    tokens.append(name)
    return tokens


def build_fix_form_ids_command(
    *,
    project: str | None = None,
    project_path: Path | str | None = None,
) -> list[str]:
    """Build the ``fix-form-element-ids`` command tokens for 1cedtcli 2027.1+."""
    name = (project or "").strip()
    path = str(project_path).strip() if project_path is not None else ""
    if bool(name) == bool(path):
        raise ValueError("fix-form-ids requires exactly one of --project or --project-path")
    tokens = ["fix-form-element-ids"]
    if name:
        tokens += ["--project-name", name]
    else:
        tokens += ["--project", path]
    return tokens


def build_export_command(
    configuration_files: Path | str,
    *,
    project: str | None = None,
    project_path: Path | str | None = None,
) -> list[str]:
    """Build the `export` command tokens for non-interactive 1cedtcli execution.

    Note: 1cedtcli itself uses `--project <path>` for a directory path and
    `--project-name <name>` for a workspace project name.
    """
    out_text = str(configuration_files).strip() if configuration_files is not None else ""
    if not out_text:
        raise ValueError("export requires --out / --configuration-files")
    name = (project or "").strip()
    path = str(project_path).strip() if project_path is not None else ""
    if bool(name) == bool(path):
        raise ValueError("export requires exactly one of --project or --project-path")
    tokens = ["export"]
    if name:
        tokens += ["--project-name", name]
    else:
        tokens += ["--project", path]
    tokens += ["--configuration-files", out_text]
    return tokens


def _clear_readonly_and_retry(func, path, exc_info_or_exc) -> None:
    exc = exc_info_or_exc[1] if isinstance(exc_info_or_exc, tuple) else exc_info_or_exc
    if isinstance(exc, PermissionError):
        with contextlib.suppress(OSError):
            mode = os.stat(path).st_mode
            extra = stat.S_IRWXU if stat.S_ISDIR(mode) else (stat.S_IWRITE | stat.S_IREAD)
            os.chmod(path, mode | extra)
        func(path)
        return
    raise exc


def _remove_tree(path: Path, *, attempts: int = 10, delay: float = 0.2) -> str | None:
    """Remove a temporary directory tree, retrying briefly on transient file locks.

    Never raises OSError so cleanup problems cannot replace a validation result.
    Returns None when the directory is gone, or the last error string when it remains.
    """
    rmtree_kwargs = (
        {"onexc": _clear_readonly_and_retry}
        if sys.version_info >= (3, 12)
        else {"onerror": _clear_readonly_and_retry}
    )
    last_error: OSError | None = None
    for attempt in range(max(1, attempts)):
        try:
            if not path.exists():
                return None
            shutil.rmtree(path, **rmtree_kwargs)
            return None
        except FileNotFoundError:
            return None
        except OSError as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(delay)
    with contextlib.suppress(OSError):
        shutil.rmtree(path, ignore_errors=True)
    try:
        if not path.exists():
            return None
    except OSError as exc:
        last_error = exc
    return str(last_error) if last_error is not None else f"temporary workspace still exists: {path}"


def _has_explicit_heap(vmargs: list[str] | tuple[str, ...] | None) -> bool:
    """True when JVM options already set an explicit maximum heap (-Xmx...)."""
    return any(str(arg).startswith("-Xmx") for arg in (vmargs or ()))


def run_validate(
    cli: Path,
    workspace: Path | None,
    output_file: Path | None = None,
    *,
    projects: list[str] | None = None,
    project_paths: list[str] | None = None,
    timeout: float = DEFAULT_COMMAND_TIMEOUT,
    vmargs: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """Run headless 1cedtcli project validation with interactive-hang guards.

    When ``workspace`` is None and only ``project_paths`` are given, an isolated temporary
    workspace is created via ``tempfile.mkdtemp`` and removed in a ``finally`` block.
    When ``output_file`` is None, a temporary TSV file is created for ``1cedtcli validate``,
    read back into ``report`` / ``reportLines`` / ``reportExists`` and removed in ``finally``.
    """
    names = [name for name in (projects or []) if name]
    paths = [path for path in (project_paths or []) if path]
    if not names and not paths:
        raise ValueError("validate requires at least one --project or --project-path")
    if workspace is None and (names or not paths):
        raise ValueError("validate requires --workspace when using --project")

    temp_workspace: Path | None = None
    temp_output_dir: Path | None = None
    cleanup_warnings: list[str] = []
    try:
        if output_file is None:
            temp_output_dir = Path(tempfile.mkdtemp(prefix="edt-bridge-validate-out-"))
            target_output = temp_output_dir / "report.tsv"
        else:
            target_output = Path(output_file)
            target_output.parent.mkdir(parents=True, exist_ok=True)

        tokens = build_validate_command(target_output, projects=names, project_paths=paths)
        if workspace is None:
            temp_workspace = Path(tempfile.mkdtemp(prefix="edt-bridge-validate-"))
            target_workspace = temp_workspace
        else:
            target_workspace = Path(workspace)

        result = run_cli_command(cli, target_workspace, tokens, timeout=timeout, vmargs=vmargs, env=env)
        if result.get("timedOut") and not _has_explicit_heap(vmargs):
            from . import i18n

            result["hint"] = i18n.t("validate.timeout-heap-hint")
        if temp_output_dir is None:
            result["outputFile"] = str(target_output)
        else:
            result["temporaryOutput"] = True
            exists = target_output.is_file()
            report_text = target_output.read_text(encoding="utf-8-sig", errors="replace") if exists else ""
            result["reportExists"] = exists
            result["reportLines"] = sum(1 for line in report_text.splitlines() if line.strip())
            result["report"] = report_text
        if temp_workspace is not None:
            result["temporaryWorkspace"] = True
    finally:
        if temp_workspace is not None:
            ws_err = _remove_tree(temp_workspace)
            if ws_err:
                cleanup_warnings.append(f"could not fully remove temporary workspace {temp_workspace}: {ws_err}")
        if temp_output_dir is not None:
            out_err = _remove_tree(temp_output_dir)
            if out_err:
                cleanup_warnings.append(f"could not fully remove temporary report directory {temp_output_dir}: {out_err}")
    if cleanup_warnings:
        result["cleanupWarning"] = "; ".join(cleanup_warnings)
    return result


def run_export(
    cli: Path,
    workspace: Path | None,
    configuration_files: Path | str,
    *,
    project: str | None = None,
    project_path: Path | str | None = None,
    timeout: float = DEFAULT_COMMAND_TIMEOUT,
    vmargs: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """Run headless 1cedtcli project export to configuration XML with interactive-hang guards.

    When ``workspace`` is None and ``project_path`` is given, an isolated temporary workspace
    is created via ``tempfile.mkdtemp`` and removed in a ``finally`` block.
    """
    out_text = str(configuration_files).strip() if configuration_files is not None else ""
    if not out_text:
        raise ValueError("export requires --out / --configuration-files")
    name = (project or "").strip()
    path = str(project_path).strip() if project_path is not None else ""
    if bool(name) == bool(path):
        raise ValueError("export requires exactly one of --project or --project-path")
    if workspace is None and name:
        raise ValueError("export requires --workspace when using --project")

    temp_workspace: Path | None = None
    cleanup_warning: str | None = None
    try:
        target_out = Path(out_text)
        target_out.mkdir(parents=True, exist_ok=True)
        tokens = build_export_command(target_out, project=name or None, project_path=path or None)
        if workspace is None:
            temp_workspace = Path(tempfile.mkdtemp(prefix="edt-bridge-export-"))
            target_workspace = temp_workspace
        else:
            target_workspace = Path(workspace)

        result = run_cli_command(cli, target_workspace, tokens, timeout=timeout, vmargs=vmargs, env=env)
        result["configurationFiles"] = str(target_out)
        if temp_workspace is not None:
            result["temporaryWorkspace"] = True
    finally:
        if temp_workspace is not None:
            ws_err = _remove_tree(temp_workspace)
            if ws_err:
                cleanup_warning = f"could not fully remove temporary workspace {temp_workspace}: {ws_err}"
    if cleanup_warning:
        result["cleanupWarning"] = cleanup_warning
    return result


def run_change_platform_version(
    cli: Path,
    workspace: Path,
    project: str,
    *,
    target_version: str | None = None,
    resume: bool = False,
    discard: bool = False,
    strict_conversion: bool = False,
    change_compatibility_mode: bool = False,
    use_fast_ibcmd: bool = False,
    with_extensions: bool = False,
    extensions: list[str] | tuple[str, ...] | None = None,
    timeout: float = 1800,
    vmargs: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """Run headless ``1cedtcli -command changePlatformVersion`` (EDT 2027.1+)."""
    tokens = build_change_platform_version_command(
        project,
        target_version=target_version,
        resume=resume,
        discard=discard,
        strict_conversion=strict_conversion,
        change_compatibility_mode=change_compatibility_mode,
        use_fast_ibcmd=use_fast_ibcmd,
        with_extensions=with_extensions,
        extensions=extensions,
    )
    cli = Path(cli)
    workspace = Path(workspace)
    version_error = require_edt_min_version(cli, (2027, 1, 0), "change-platform-version")
    if version_error:
        return {
            "ok": False,
            "timedOut": False,
            "exitCode": None,
            "timeoutSeconds": timeout,
            "command": tokens,
            "project": project.strip(),
            "workspace": str(workspace),
            "edtInstall": str(cli.parent),
            "stdout": "",
            "stderr": "",
            "error": version_error,
        }
    result = run_cli_command(cli, workspace, tokens, timeout=timeout, vmargs=vmargs, env=env)
    result["project"] = project.strip()
    if result.get("timedOut") and not _has_explicit_heap(vmargs):
        from . import i18n

        result["hint"] = i18n.t("validate.timeout-heap-hint")
    return result


def run_clean_refs(
    cli: Path,
    workspace: Path,
    project: str,
    *,
    apply: bool = False,
    verbose: bool = False,
    clean_spreadsheets: bool = False,
    timeout: float = DEFAULT_COMMAND_TIMEOUT,
    vmargs: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """Run headless ``1cedtcli -command experimental:clean-refs`` (EDT 2027.1+)."""
    tokens = build_clean_refs_command(
        project,
        apply=apply,
        verbose=verbose,
        clean_spreadsheets=clean_spreadsheets,
    )
    cli = Path(cli)
    workspace = Path(workspace)
    version_error = require_edt_min_version(cli, (2027, 1, 0), "clean-refs")
    if version_error:
        return {
            "ok": False,
            "applied": False,
            "dryRun": not bool(apply),
            "timedOut": False,
            "exitCode": None,
            "timeoutSeconds": timeout,
            "command": tokens,
            "project": project.strip(),
            "workspace": str(workspace),
            "edtInstall": str(cli.parent),
            "stdout": "",
            "stderr": "",
            "error": version_error,
        }
    result = run_cli_command(cli, workspace, tokens, timeout=timeout, vmargs=vmargs, env=env)
    result["project"] = project.strip()
    result["dryRun"] = not bool(apply)
    result["applied"] = bool(apply) and bool(result.get("ok"))
    return result


def run_fix_form_ids(
    cli: Path,
    workspace: Path | None = None,
    *,
    project: str | None = None,
    project_path: Path | str | None = None,
    timeout: float = DEFAULT_COMMAND_TIMEOUT,
    vmargs: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """Run headless ``1cedtcli -command fix-form-element-ids`` (EDT 2027.1+).

    When ``workspace`` is None and ``project_path`` is given, an isolated temporary workspace is
    created via ``tempfile.mkdtemp`` and removed in a ``finally`` block.
    """
    name = (project or "").strip()
    path = str(project_path).strip() if project_path is not None else ""
    if bool(name) == bool(path):
        raise ValueError("fix-form-ids requires exactly one of --project or --project-path")
    if workspace is None and name:
        raise ValueError("fix-form-ids requires --workspace when using --project")

    tokens = build_fix_form_ids_command(project=name or None, project_path=path or None)
    cli = Path(cli)
    version_error = require_edt_min_version(cli, (2027, 1, 0), "fix-form-ids")
    if version_error:
        return {
            "ok": False,
            "timedOut": False,
            "exitCode": None,
            "timeoutSeconds": timeout,
            "command": tokens,
            "workspace": str(workspace) if workspace is not None else None,
            "edtInstall": str(cli.parent),
            "stdout": "",
            "stderr": "",
            "error": version_error,
        }

    temp_workspace: Path | None = None
    cleanup_warning: str | None = None
    try:
        if workspace is None:
            temp_workspace = Path(tempfile.mkdtemp(prefix="edt-bridge-fix-form-ids-"))
            target_workspace = temp_workspace
        else:
            target_workspace = Path(workspace)
        result = run_cli_command(cli, target_workspace, tokens, timeout=timeout, vmargs=vmargs, env=env)
        if temp_workspace is not None:
            result["temporaryWorkspace"] = True
    finally:
        if temp_workspace is not None:
            ws_err = _remove_tree(temp_workspace)
            if ws_err:
                cleanup_warning = f"could not fully remove temporary workspace {temp_workspace}: {ws_err}"
    if cleanup_warning:
        result["cleanupWarning"] = cleanup_warning
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--lock", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a CLI command is required after --")
    return supervise(command, args.state, args.output, args.lock)


if __name__ == "__main__":
    raise SystemExit(main())
