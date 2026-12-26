"""Direct 1C:Enterprise platform CLI helpers: ibcmd config check and 1cv8 update runs.

Both operations run without starting an EDT JVM and honor EDT_BRIDGE_AUTOSTART=0.
Every child process starts with stdin closed (subprocess.DEVNULL), a hard timeout,
process-tree termination on timeout, and credential redaction in all returned fields.
"""
from __future__ import annotations

import argparse
import contextlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable, Mapping, Sequence

from . import headless, i18n
from ._file_copy import fast_copyfile

DEFAULT_CHECK_TIMEOUT = 300
DEFAULT_UPDATE_TIMEOUT = 600
DEFAULT_UPDATE_COMMAND = "ЗапуститьОбновлениеИнформационнойБазы; ЗавершитьРаботуСистемы"
REDACTED = "***"
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)\.(\d+)$")
_LINUX_ARCHES = ("x86_64", "i386", "arm64", "aarch64")
_AUTH_PROMPTS = (
    "требуется аутентификация в информационной базе",
    "имя пользователя:",
    "authentication in the infobase is required",
    "user name:",
)
_ERROR_LINE_RE = re.compile(
    r"(?:\[ERROR\]|^\s*(?:error|ошибка)\s*:)", re.IGNORECASE
)
_PWD_PARAM_RE = re.compile(r'(?i)(pwd=)(?:"([^"]*)"|\'([^\']*)\'|([^;\s]+))')
_DATA_FILE = "1Cv8.1CD"


def _positive_seconds(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError("use a whole number of seconds, 1 or more")
    return value


def _executable_candidates(name: str, *, windows: bool | None = None) -> tuple[str, ...]:
    is_win = (os.name == "nt") if windows is None else windows
    if is_win and not name.lower().endswith(".exe"):
        return (f"{name}.exe", name)
    return (name,)


def _first_in_dir(directory: Path, names: Sequence[str]) -> Path | None:
    for candidate in names:
        path = directory / candidate
        if path.is_file():
            return path
    return None


def _default_platform_roots(*, windows: bool | None = None) -> tuple[Path, ...]:
    is_win = (os.name == "nt") if windows is None else windows
    if is_win:
        return (Path(r"C:\Program Files\1cv8"), Path(r"C:\Program Files (x86)\1cv8"))
    return (Path("/opt/1cv8"),)


def _version_key(name: str) -> tuple[int, int, int, int] | None:
    match = _VERSION_RE.fullmatch(name)
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def find_platform_executable(
    executable: str,
    platform_bin: Path | str | None = None,
    *,
    environ: Mapping[str, str] = os.environ,
    search_roots: Sequence[Path] | None = None,
    windows: bool | None = None,
) -> tuple[Path | None, str | None]:
    """Locate `ibcmd` or `1cv8` from --platform-bin, EDT_BRIDGE_TEST_PLATFORM, standard installs, or PATH."""
    names = _executable_candidates(executable, windows=windows)
    if platform_bin is not None:
        base = Path(platform_bin)
        found = _first_in_dir(base, names) or _first_in_dir(base / "bin", names)
        if found is not None:
            return found, None
        return None, f"{executable} not found in {base}"

    env_platform = (environ.get("EDT_BRIDGE_TEST_PLATFORM") or "").strip()
    if env_platform:
        base = Path(env_platform)
        found = _first_in_dir(base, names) or _first_in_dir(base / "bin", names)
        if found is not None:
            return found, None

    roots = _default_platform_roots(windows=windows) if search_roots is None else tuple(search_roots)
    discovered: list[tuple[tuple[int, int, int, int], Path]] = []
    seen: set[Path] = set()

    def _inspect_version_dir(directory: Path) -> None:
        key = _version_key(directory.name)
        if key is None or not directory.is_dir():
            return
        for candidate_dir in (directory / "bin", directory):
            found = _first_in_dir(candidate_dir, names)
            if found is not None:
                resolved = found.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    discovered.append((key, resolved))
                return

    for root in roots:
        if not root.is_dir():
            continue
        _inspect_version_dir(root)
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir():
                continue
            _inspect_version_dir(child)
            if child.name in _LINUX_ARCHES:
                try:
                    subchildren = sorted(child.iterdir())
                except OSError:
                    continue
                for version_dir in subchildren:
                    _inspect_version_dir(version_dir)

    if discovered:
        discovered.sort(key=lambda item: item[0], reverse=True)
        return discovered[0][1], None

    for candidate in names:
        located = shutil.which(candidate)
        if located:
            return Path(located), None

    return None, (
        f"{executable} not found: pass --platform-bin or set EDT_BRIDGE_TEST_PLATFORM "
        "to the 1C:Enterprise platform bin directory"
    )


def decode_ibcmd_output(raw: bytes) -> str:
    """Decode ibcmd output: strict UTF-8 first, falling back to CP866 on Windows."""
    if not raw:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        if os.name == "nt":
            return raw.decode("cp866", errors="replace")
        return raw.decode("utf-8", errors="replace")


def decode_platform_log(path: Path, *, max_bytes: int = 262_144) -> str:
    """Decode a 1C /Out log file (UTF-16 BOM, UTF-8-SIG, or Windows CP1251 fallback)."""
    if not path.is_file():
        return ""
    with path.open("rb") as handle:
        data = handle.read(max_bytes)
    if not data:
        return ""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace").strip()
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace").strip()
    try:
        return data.decode("utf-8").strip()
    except UnicodeDecodeError:
        return data.decode("cp1251" if os.name == "nt" else "utf-8", errors="replace").strip()


def redact_text(text: str, secrets: Sequence[str] = ()) -> str:
    result = text
    for secret in secrets:
        if secret:
            result = result.replace(secret, REDACTED)
    return result


def _extract_connection_secrets(connection_string: str | None) -> tuple[str, ...]:
    if not connection_string:
        return ()
    found: list[str] = []
    for match in _PWD_PARAM_RE.finditer(connection_string):
        value = match.group(2) or match.group(3) or match.group(4) or ""
        if value:
            found.append(value)
    return tuple(dict.fromkeys(found))


def redact_command(argv: Sequence[str], secrets: Sequence[str] = ()) -> list[str]:
    """Return a copy of argv with password options and literal secrets replaced by ***."""
    safe: list[str] = []
    mask_next = False
    for arg in argv:
        text = str(arg)
        if mask_next:
            safe.append(REDACTED)
            mask_next = False
            continue
        low = text.lower()
        if low == "/p":
            safe.append(text)
            mask_next = True
            continue
        if low.startswith("/p") and len(text) > 2:
            safe.append(text[:2] + REDACTED)
            continue
        if low.startswith("--password="):
            safe.append("--password=" + REDACTED)
            continue
        if low.startswith("--database-password="):
            safe.append("--database-password=" + REDACTED)
            continue
        masked = _PWD_PARAM_RE.sub(r"\1" + REDACTED, text)
        safe.append(redact_text(masked, secrets))
    return safe


def run_platform_process(
    argv: Sequence[str],
    *,
    timeout: float,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    secrets: Sequence[str] = (),
    decoder: Callable[[bytes], str] = decode_ibcmd_output,
) -> dict:
    """Run one platform process with DEVNULL stdin, hard timeout, and process-tree kill."""
    if timeout <= 0:
        raise ValueError("timeout must be a positive number of seconds")
    cmd = [str(part) for part in argv]
    safe_cmd = redact_command(cmd, secrets)
    popen_kwargs = (
        {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd) if cwd is not None else None,
            env=dict(env) if env is not None else None,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            **popen_kwargs,
        )
    except OSError as exc:
        return {
            "exitCode": None,
            "timedOut": False,
            "command": safe_cmd,
            "output": "",
            "durationSec": round(time.monotonic() - started, 3),
            "error": redact_text(f"failed to launch {Path(cmd[0]).name}: {exc}", secrets),
        }

    timed_out = False
    raw_out = b""
    try:
        try:
            raw_out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            headless.kill_process_tree(proc.pid)
            with contextlib.suppress(OSError):
                proc.kill()
            try:
                raw_out, _ = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                raw_out = b""
        except BaseException:
            headless.kill_process_tree(proc.pid)
            with contextlib.suppress(OSError):
                proc.kill()
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                proc.wait(timeout=5)
            raise
    finally:
        if proc.stdout is not None:
            with contextlib.suppress(OSError):
                proc.stdout.close()

    output = redact_text(decoder(raw_out or b"").strip(), secrets)
    return {
        "exitCode": None if timed_out else proc.returncode,
        "timedOut": timed_out,
        "command": safe_cmd,
        "output": output,
        "durationSec": round(time.monotonic() - started, 3),
    }


def _needs_infobase_user(output: str) -> bool:
    low = (output or "").casefold()
    return any(marker in low for marker in _AUTH_PROMPTS)


def _extract_ibcmd_errors(output: str, failed: bool) -> list[str]:
    lines = [line.strip() for line in (output or "").splitlines() if line.strip()]
    if not lines:
        return []
    matched = [line for line in lines if _ERROR_LINE_RE.search(line)]
    if matched:
        return list(dict.fromkeys(matched))
    if failed:
        return list(dict.fromkeys(lines))
    return []


def _resolve_password(password_env: str | None, environ: Mapping[str, str]) -> tuple[str | None, str | None]:
    if password_env is None:
        return None, None
    name = password_env.strip()
    if not name:
        return None, "--password-env requires an environment variable name"
    value = environ.get(name)
    if value is None:
        return None, f"environment variable {name} (from --password-env) is not set"
    return value, None


def add_check_arguments(parser: argparse.ArgumentParser) -> None:
    """Register CLI arguments for `edt-bridge-mcp check`."""
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--xml-dir", type=Path, metavar="PATH", help=i18n.t("check.xml-dir"))
    source.add_argument("--cf", type=Path, metavar="PATH", help=i18n.t("check.cf"))
    source.add_argument("--cfe", type=Path, metavar="PATH", help=i18n.t("check.cfe"))
    source.add_argument("--project-path", type=Path, metavar="PATH", help=i18n.t("check.project-path"))
    parser.add_argument("--infobase", type=Path, metavar="PATH", help=i18n.t("check.infobase"))
    parser.add_argument("--extension", metavar="NAME", help=i18n.t("check.extension"))
    parser.add_argument("--platform-bin", type=Path, metavar="PATH", help=i18n.t("check.platform-bin"))
    parser.add_argument("--user", metavar="USER", help=i18n.t("check.user"))
    parser.add_argument("--password-env", metavar="VAR", help=i18n.t("check.password-env"))
    parser.add_argument("--timeout", type=_positive_seconds, default=DEFAULT_CHECK_TIMEOUT,
                        help=i18n.t("check.timeout"))
    parser.add_argument("--json", action="store_true", help=i18n.t("output.json"))


def _check_error(message: str, *, stage: str = "validation", started: float) -> dict:
    return {
        "ok": False,
        "exitCode": None,
        "timedOut": False,
        "stage": stage,
        "command": [],
        "errors": [message],
        "output": "",
        "durationSec": round(time.monotonic() - started, 3),
        "error": message,
    }


def check_config(
    *,
    xml_dir: Path | str | None = None,
    cf: Path | str | None = None,
    cfe: Path | str | None = None,
    project_path: Path | str | None = None,
    infobase: Path | str | None = None,
    extension: str | None = None,
    platform_bin: Path | str | None = None,
    user: str | None = None,
    password_env: str | None = None,
    timeout: float = DEFAULT_CHECK_TIMEOUT,
    environ: Mapping[str, str] = os.environ,
    runner: Callable[..., dict] = run_platform_process,
) -> dict:
    """Run `ibcmd config check` without starting EDT, using a disposable file infobase when needed."""
    started = time.monotonic()
    if timeout <= 0:
        return _check_error("timeout must be a positive number of seconds", started=started)

    sources = [name for name, val in (
        ("--xml-dir", xml_dir), ("--cf", cf), ("--cfe", cfe), ("--project-path", project_path),
    ) if val is not None]
    if len(sources) > 1:
        return _check_error(
            f"choose only one source among {', '.join(sources)}", started=started
        )
    if not sources and infobase is None:
        return _check_error(
            "pass one of --xml-dir, --cf, --cfe, --project-path, or --infobase", started=started
        )

    resolved_xml: Path | None = None
    resolved_cf: Path | None = None
    resolved_cfe: Path | None = None
    resolved_ib: Path | None = None

    if project_path is not None:
        proj = Path(project_path).resolve()
        if not proj.is_dir():
            return _check_error(f"--project-path directory does not exist: {proj}", started=started)
        if (proj / "Configuration.xml").is_file():
            resolved_xml = proj
        elif (proj / "src" / "Configuration" / "Configuration.mdo").is_file() or (proj / ".project").is_file():
            return _check_error(
                f"{proj} is an EDT project without Configuration.xml; ibcmd checks 1C XML dumps, "
                ".cf/.cfe files, or file infobases (export XML first or use edt-bridge-mcp validate --project-path)",
                started=started,
            )
        else:
            return _check_error(
                f"Configuration.xml not found in --project-path {proj}", started=started
            )
    elif xml_dir is not None:
        resolved_xml = Path(xml_dir).resolve()
        if not resolved_xml.is_dir() or not (resolved_xml / "Configuration.xml").is_file():
            return _check_error(
                f"--xml-dir must be an exported configuration directory containing Configuration.xml: {resolved_xml}",
                started=started,
            )
    elif cf is not None:
        resolved_cf = Path(cf).resolve()
        if not resolved_cf.is_file() or resolved_cf.suffix.lower() != ".cf":
            return _check_error(f"--cf must name an existing .cf file: {resolved_cf}", started=started)
    elif cfe is not None:
        resolved_cfe = Path(cfe).resolve()
        if not resolved_cfe.is_file() or resolved_cfe.suffix.lower() != ".cfe":
            return _check_error(f"--cfe must name an existing .cfe file: {resolved_cfe}", started=started)

    if infobase is not None:
        resolved_ib = Path(infobase).resolve()
        if not resolved_ib.is_dir() or not (resolved_ib / _DATA_FILE).is_file():
            return _check_error(
                f"--infobase must be a file infobase directory containing {_DATA_FILE}: {resolved_ib}",
                started=started,
            )

    ext_name = (extension or "").strip() or None
    if resolved_cfe is not None and ext_name is None:
        ext_name = resolved_cfe.stem
    if ext_name is not None and not ext_name.isidentifier():
        return _check_error(f"--extension must be a valid 1C identifier: {ext_name!r}", started=started)

    password, pwd_error = _resolve_password(password_env, environ)
    if pwd_error:
        return _check_error(pwd_error, started=started)
    secrets = (password,) if password else ()

    ibcmd, find_error = find_platform_executable("ibcmd", platform_bin, environ=environ)
    if ibcmd is None:
        return _check_error(find_error or "ibcmd not found", stage="discovery", started=started)

    deadline = started + float(timeout)

    def _remaining() -> float:
        return max(0.001, deadline - time.monotonic())

    def _auth_args() -> list[str]:
        args: list[str] = []
        if user:
            args.append(f"--user={user}")
        if password:
            args.append(f"--password={password}")
        return args

    def _step_failed(stage_name: str, res: dict) -> dict | None:
        if res.get("error"):
            return {
                "ok": False,
                "exitCode": res["exitCode"],
                "timedOut": res["timedOut"],
                "stage": stage_name,
                "command": res["command"],
                "errors": [res["error"]],
                "output": res["output"],
                "durationSec": round(time.monotonic() - started, 3),
                "error": res["error"],
            }
        if res["timedOut"]:
            msg = f"ibcmd timed out after {timeout} s during {stage_name} and its process tree was terminated"
            return {
                "ok": False,
                "exitCode": None,
                "timedOut": True,
                "stage": stage_name,
                "command": res["command"],
                "errors": [msg],
                "output": res["output"],
                "durationSec": round(time.monotonic() - started, 3),
                "error": msg,
            }
        auth_prompt = _needs_infobase_user(res["output"])
        has_error_tag = "[ERROR]" in (res["output"] or "")
        failed = (res["exitCode"] != 0) or auth_prompt or has_error_tag
        if not failed:
            return None
        errors = _extract_ibcmd_errors(res["output"], failed=True)
        if auth_prompt:
            msg = "infobase authentication required: pass --user (and --password-env if needed)"
            if msg not in errors:
                errors.insert(0, msg)
        elif errors:
            msg = errors[0]
        else:
            msg = f"ibcmd {stage_name} failed with exit code {res['exitCode']}"
        return {
            "ok": False,
            "exitCode": res["exitCode"],
            "timedOut": False,
            "stage": stage_name,
            "command": res["command"],
            "errors": errors,
            "output": res["output"],
            "durationSec": round(time.monotonic() - started, 3),
            "error": msg,
        }

    with tempfile.TemporaryDirectory(prefix="edt-bridge-ibcmd-check-") as tmp:
        root = Path(tmp)
        data_dir = root / "ibcmd-data"
        has_artifact = any(item is not None for item in (resolved_xml, resolved_cf, resolved_cfe))

        if resolved_ib is not None and not has_artifact:
            db_path = resolved_ib
        elif resolved_ib is not None and has_artifact:
            db_path = root / "infobase"
            db_path.mkdir()
            fast_copyfile(resolved_ib / _DATA_FILE, db_path / _DATA_FILE)
        else:
            db_path = root / "infobase"
            create_argv = [
                str(ibcmd), "infobase", "create",
                f"--db-path={db_path}", f"--data={data_dir}",
            ]
            create_res = runner(create_argv, timeout=_remaining(), cwd=root, env=environ, secrets=secrets)
            failure = _step_failed("infobase_create", create_res)
            if failure is not None:
                return failure

        common_config = [f"--db-path={db_path}", f"--data={data_dir}", *_auth_args()]
        ext_args = [f"--extension={ext_name}"] if ext_name else []

        if resolved_xml is not None:
            import_argv = [str(ibcmd), "config", "import", *common_config, *ext_args, str(resolved_xml)]
            import_res = runner(import_argv, timeout=_remaining(), cwd=root, env=environ, secrets=secrets)
            failure = _step_failed("config_import", import_res)
            if failure is not None:
                return failure
        elif resolved_cf is not None:
            load_argv = [str(ibcmd), "config", "load", *common_config, str(resolved_cf)]
            load_res = runner(load_argv, timeout=_remaining(), cwd=root, env=environ, secrets=secrets)
            failure = _step_failed("config_load", load_res)
            if failure is not None:
                return failure
        elif resolved_cfe is not None:
            load_argv = [str(ibcmd), "config", "load", *common_config, *ext_args, str(resolved_cfe)]
            load_res = runner(load_argv, timeout=_remaining(), cwd=root, env=environ, secrets=secrets)
            failure = _step_failed("config_load", load_res)
            if failure is not None:
                return failure

        check_argv = [str(ibcmd), "config", "check", *common_config, *ext_args]
        check_res = runner(check_argv, timeout=_remaining(), cwd=root, env=environ, secrets=secrets)
        failure = _step_failed("config_check", check_res)
        if failure is not None:
            return failure

        return {
            "ok": True,
            "exitCode": check_res["exitCode"],
            "timedOut": False,
            "stage": "config_check",
            "command": check_res["command"],
            "errors": [],
            "output": check_res["output"],
            "durationSec": round(time.monotonic() - started, 3),
        }


def run_check(args: argparse.Namespace) -> dict:
    return check_config(
        xml_dir=args.xml_dir,
        cf=args.cf,
        cfe=args.cfe,
        project_path=args.project_path,
        infobase=args.infobase,
        extension=args.extension,
        platform_bin=args.platform_bin,
        user=args.user,
        password_env=args.password_env,
        timeout=args.timeout,
    )


def add_run_update_arguments(parser: argparse.ArgumentParser) -> None:
    """Register CLI arguments for `edt-bridge-mcp run-update`."""
    parser.add_argument("--platform-bin", type=Path, metavar="PATH", help=i18n.t("run-update.platform-bin"))
    parser.add_argument("--ib-path", type=Path, metavar="PATH", help=i18n.t("run-update.ib-path"))
    parser.add_argument("--ib-server", metavar="HOST", help=i18n.t("run-update.ib-server"))
    parser.add_argument("--ib-ref", metavar="NAME", help=i18n.t("run-update.ib-ref"))
    parser.add_argument("--connection-string", metavar="STR", help=i18n.t("run-update.connection-string"))
    parser.add_argument("--user", metavar="USER", help=i18n.t("run-update.user"))
    parser.add_argument("--password-env", metavar="VAR", help=i18n.t("run-update.password-env"))
    parser.add_argument("--command", default=DEFAULT_UPDATE_COMMAND, metavar="TEXT",
                        help=i18n.t("run-update.command"))
    parser.add_argument("--execute", type=Path, metavar="PATH", help=i18n.t("run-update.execute"))
    parser.add_argument("--uc", metavar="CODE", help=i18n.t("run-update.uc"))
    parser.add_argument("--timeout", type=_positive_seconds, default=DEFAULT_UPDATE_TIMEOUT,
                        help=i18n.t("run-update.timeout"))


def _update_error(message: str, *, stage: str = "validation", started: float) -> dict:
    return {
        "ok": False,
        "exitCode": None,
        "timedOut": False,
        "stage": stage,
        "command": [],
        "log": "",
        "output": "",
        "durationSec": round(time.monotonic() - started, 3),
        "error": message,
    }


def run_infobase_update(
    *,
    ib_path: Path | str | None = None,
    ib_server: str | None = None,
    ib_ref: str | None = None,
    connection_string: str | None = None,
    user: str | None = None,
    password_env: str | None = None,
    command: str | None = DEFAULT_UPDATE_COMMAND,
    execute: Path | str | None = None,
    uc: str | None = None,
    platform_bin: Path | str | None = None,
    timeout: float = DEFAULT_UPDATE_TIMEOUT,
    environ: Mapping[str, str] = os.environ,
    runner: Callable[..., dict] = run_platform_process,
) -> dict:
    """Run 1cv8 ENTERPRISE update handlers or startup command with /Out capture and hard timeout."""
    started = time.monotonic()
    if timeout <= 0:
        return _update_error("timeout must be a positive number of seconds", started=started)

    has_file = ib_path is not None
    has_server = bool(ib_server or ib_ref)
    has_conn = bool(connection_string and connection_string.strip())
    if sum((has_file, has_server, has_conn)) != 1:
        return _update_error(
            "specify exactly one infobase target: --ib-path, --ib-server with --ib-ref, or --connection-string",
            started=started,
        )

    conn_args: list[str]
    if has_file:
        resolved_ib = Path(ib_path).resolve()
        if not resolved_ib.is_dir():
            return _update_error(f"--ib-path directory does not exist: {resolved_ib}", started=started)
        conn_args = ["/F", str(resolved_ib)]
    elif has_server:
        if not (ib_server and ib_server.strip()) or not (ib_ref and ib_ref.strip()):
            return _update_error("both --ib-server and --ib-ref are required for a server infobase", started=started)
        conn_args = ["/S", f"{ib_server.strip()}\\{ib_ref.strip()}"]
    else:
        conn_args = ["/IBConnectionString", connection_string.strip()]

    exec_args: list[str] = []
    if execute is not None:
        resolved_epf = Path(execute).resolve()
        if not resolved_epf.is_file() or resolved_epf.suffix.lower() != ".epf":
            return _update_error(f"--execute must name an existing .epf file: {resolved_epf}", started=started)
        exec_args = ["/Execute", str(resolved_epf)]

    password, pwd_error = _resolve_password(password_env, environ)
    if pwd_error:
        return _update_error(pwd_error, started=started)
    secrets = tuple(dict.fromkeys([
        *(item for item in (password,) if item),
        *_extract_connection_secrets(connection_string if has_conn else None),
    ]))

    exe, find_error = find_platform_executable("1cv8", platform_bin, environ=environ)
    if exe is None:
        return _update_error(find_error or "1cv8 not found", stage="discovery", started=started)

    auth_args: list[str] = []
    if user:
        auth_args += ["/N", user]
    if password:
        auth_args += ["/P", password]

    uc_args = ["/UC", uc] if uc else []
    cmd_args = ["/C", command] if command else []

    with tempfile.TemporaryDirectory(prefix="edt-bridge-run-update-") as tmp:
        root = Path(tmp)
        out_log = root / "enterprise-out.log"
        argv = [
            str(exe), "ENTERPRISE",
            *conn_args,
            *auth_args,
            *uc_args,
            *exec_args,
            *cmd_args,
            "/DisableStartupDialogs",
            "/DisableStartupMessages",
            "/DisableSplash",
            "/Out", str(out_log),
        ]
        res = runner(argv, timeout=float(timeout), cwd=root, env=environ, secrets=secrets)
        log_text = redact_text(decode_platform_log(out_log), secrets)
        duration = round(time.monotonic() - started, 3)

        if res.get("error"):
            return {
                "ok": False,
                "exitCode": res["exitCode"],
                "timedOut": res["timedOut"],
                "stage": "enterprise",
                "command": res["command"],
                "log": log_text,
                "output": res["output"],
                "durationSec": duration,
                "error": res["error"],
            }
        if res["timedOut"]:
            msg = f"1cv8 ENTERPRISE timed out after {timeout} s and its process tree was terminated"
            return {
                "ok": False,
                "exitCode": None,
                "timedOut": True,
                "stage": "enterprise",
                "command": res["command"],
                "log": log_text,
                "output": res["output"],
                "durationSec": duration,
                "error": msg,
            }
        ok = res["exitCode"] == 0
        payload = {
            "ok": ok,
            "exitCode": res["exitCode"],
            "timedOut": False,
            "stage": "enterprise",
            "command": res["command"],
            "log": log_text,
            "output": res["output"],
            "durationSec": duration,
        }
        if not ok:
            detail = log_text.splitlines()[0].strip() if log_text else ""
            payload["error"] = (
                f"1cv8 ENTERPRISE exited with code {res['exitCode']}"
                + (f": {detail}" if detail else "")
            )
        return payload


def run_update(args: argparse.Namespace) -> dict:
    return run_infobase_update(
        ib_path=args.ib_path,
        ib_server=args.ib_server,
        ib_ref=args.ib_ref,
        connection_string=args.connection_string,
        user=args.user,
        password_env=args.password_env,
        command=args.command,
        execute=args.execute,
        uc=args.uc,
        platform_bin=args.platform_bin,
        timeout=args.timeout,
    )
