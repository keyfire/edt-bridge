"""self-update: refresh the plugin jar in EDT's dropins from GitHub Releases, the
python wrapper itself from PyPI (when published), and the wrapper plugins.

    edt-bridge-mcp self-update [--jar-only | --pip-only | --plugins-only] [--from PATH | --version X.Y.Z]

Jar update:
- downloads the latest release asset ``io.github.keyfire.edtbridge_*.jar`` and verifies it
  against the release's ``SHA256SUMS.txt``;
- puts it into ``<EDT>/dropins`` and removes older copies (two singletons of the same bundle
  make Equinox resolve an arbitrary one);
- never touches a GUI EDT: with one running, the new jar simply applies on its next restart.
  A running headless ``1cedtcli`` keeps the OLD jar loaded until it is restarted - the wrapper
  restarts it automatically on the next auto-start.

Wrapper update:
- downloads the wheel from PyPI (or copies the package out of a checkout given with ``--from``)
  and replaces the package inside ``site-packages`` with the standard library alone - no pip, no
  pipx, no build backend.
- the exes in ``Scripts`` are never touched. They are what a running client holds open, and
  Windows will not let them be replaced; they do not need to be, since the stub launches whatever
  code is in site-packages next time. Installers are no use here anyway: pipx 1.15 builds its
  venvs through uv and a uv-built venv has no pip in it at all.
- ``pipx_metadata.json`` is corrected, so ``pipx list`` does not go on reporting the old version.

Plugin update:
- wrapper plugins (the distributions publishing ``edt_bridge.tools`` entry points) are updated
  through pip, unlike the wrapper itself: a plugin has no exe for a running client to hold, so
  pip's route is safe here - and it is the only route that knows the plugin's source. That source
  is read from each plugin's ``direct_url.json`` (PEP 610): a git install updates from its
  repository URL, a registry install by project name (honouring ``EDT_BRIDGE_PLUGIN_INDEX`` as
  the index URL). pip itself is reached the way the environment allows: ``pipx runpip`` for a
  pipx venv (works even though a uv-built venv has no pip module), the venv's own pip otherwise.

Exit codes:
- ``0`` every step asked for succeeded;
- ``1`` the bridge itself did not update (the jar or the wrapper), or nothing did;
- ``2`` the bridge is current and only a wrapper plugin is not.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from io import BytesIO
from pathlib import Path

from . import __version__, cli, i18n, plugins

RELEASES_LATEST = "https://api.github.com/repos/keyfire/edt-bridge/releases/latest"
RELEASES_BY_TAG = "https://api.github.com/repos/keyfire/edt-bridge/releases/tags/v{version}"
JAR_PREFIX = "io.github.keyfire.edtbridge_"
_HTTP_RETRY_DELAYS = (1.0, 2.0)


def log(message: str) -> None:
    print(f"[self-update] {message}", flush=True)


def _is_transient_http_error(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 429 or 500 <= exc.code < 600
    return isinstance(exc, (
        urllib.error.URLError,
        ssl.SSLError,
        TimeoutError,
        ConnectionError,
        http.client.HTTPException,
    ))


def _with_http_retry(action):
    delays = _HTTP_RETRY_DELAYS
    for attempt in range(len(delays) + 1):
        try:
            return action()
        except Exception as exc:
            if attempt >= len(delays) or not _is_transient_http_error(exc):
                raise
            time.sleep(delays[attempt])


def _fetch_json(url: str) -> dict:
    def _once() -> dict:
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))

    return _with_http_retry(_once)


def _download(url: str, target: Path) -> None:
    def _once() -> None:
        with urllib.request.urlopen(url, timeout=600) as resp, open(target, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)

    _with_http_retry(_once)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


_WINDOWS_VERSION = re.compile(r"(?<![0-9.])([0-9]+(?:\.[0-9]+){1,3})(?:\+([0-9]+))?(?=$|[-_\s)])")


_BUILD_ID = re.compile(r"^\s*eclipse\.buildId\s*=\s*([0-9]+(?:\.[0-9]+){2})(?:\.([0-9]+))?\s*$", re.M)


def _installed_build(edt_dir: Path) -> tuple[tuple[int, ...], int] | None:
    """The version and build EDT records in configuration/config.ini, such as 2026.2.2.21.

    The launcher keeps a release line in one directory and updates it in place, so the name
    "1C_EDT 2026.2" can hold 2026.2.2 while "1C_EDT (Lite) 2026.2.0" holds what it says.
    """
    try:
        text = (edt_dir / "configuration" / "config.ini").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = _BUILD_ID.search(text)
    if not match:
        return None
    return tuple(map(int, match[1].split("."))), int(match[2] or 0)


def _newest_first(dirs, edt_dir=lambda directory: directory) -> list[Path]:
    """Order by the build EDT records, or by the dotted version and build in the name without one."""
    def rank(directory: Path) -> tuple[tuple[int, ...], int, str]:
        recorded = _installed_build(edt_dir(directory))
        if recorded:
            return recorded[0], recorded[1], directory.name
        match = _WINDOWS_VERSION.search(directory.name)
        if not match:
            return (), 0, directory.name
        return tuple(map(int, match[1].split("."))), int(match[2] or 0), directory.name

    return sorted(dirs, key=rank, reverse=True)


def windows_installs() -> list[Path]:
    """Where EDT may be installed on Windows, in order of preference. The directories are not
    checked for an executable - that is up to the caller, who knows which one it needs.

    The 1cedtstart launcher keeps EDT in the `1cedt` subfolder of a per-user installation. 1C:Installer
    puts it directly into a component under Program Files, with `dropins` beside `1cedt.exe`. The
    `1c-edt-start-*` component next to those is the launcher, not EDT.
    """
    installs: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        base = Path(local) / "1C" / "1cedtstart" / "installations"
        installs += [inst / "1cedt" for inst in _newest_first(base.glob("*"), lambda inst: inst / "1cedt")]
    programs = os.environ.get("ProgramFiles")
    if programs:
        components = Path(programs) / "1C" / "1CE" / "components"
        installs += _newest_first(components.glob("1c-edt-[0-9]*"))
    return installs


_REQUIRED_JAVA = re.compile(r"^\s*-Dosgi\.requiredJavaVersion=([0-9]+)\s*$", re.M)
_JAVA_VERSION = re.compile(r'^JAVA_VERSION="(?:1\.)?([0-9]+)', re.M)


def _java_major(home: Path) -> int | None:
    """The feature version a JDK or JRE records in its `release` file: 25 for "25.0.2"."""
    try:
        match = _JAVA_VERSION.search((home / "release").read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return int(match[1]) if match else None


def _env_key(environ, name: str) -> str:
    """The key under which the environment keeps a variable. Windows names ignore case, and a copy
    of os.environ there is a plain dict with upper-case keys."""
    if os.name == "nt":
        for key in environ:
            if key.upper() == name.upper():
                return key
    return name


def _env(environ, name: str) -> str:
    return environ.get(_env_key(environ, name)) or ""


def _java_launcher(home: Path) -> bool:
    return (home / "bin" / ("javaw.exe" if os.name == "nt" else "java")).exists()


def _registry_program_files() -> str:
    """ProgramFilesDir of the Windows registry; empty elsewhere or when it cannot be read."""
    if os.name != "nt":
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion") as key:
            return str(winreg.QueryValueEx(key, "ProgramFilesDir")[0])
    except OSError:
        return ""


def _program_files(environ) -> str:
    """The Program Files directory. An MCP host may start the server with a short list of variables
    and no ProgramFiles among them; the registry still names the directory."""
    return _env(environ, "ProgramFiles") or _env(environ, "ProgramW6432") or _registry_program_files()


def _required_java(edt_dir: Path) -> int | None:
    """The Java feature version 1cedt.ini requires; None when the ini names its own `-vm` or no version."""
    try:
        ini = (Path(edt_dir) / "1cedt.ini").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if any(line.strip() == "-vm" for line in ini.splitlines()):
        return None
    match = _REQUIRED_JAVA.search(ini)
    return int(match[1]) if match else None


def _path_java(environ) -> tuple[Path, int | None] | None:
    """The JDK of the java on PATH and its feature version; None without a java on PATH."""
    on_path = shutil.which("javaw" if os.name == "nt" else "java", path=_env(environ, "PATH"))
    if not on_path:
        return None
    home = Path(on_path).resolve().parent.parent
    return home, _java_major(home)


def edt_java(edt_dir: Path, environ=None) -> Path | None:
    """The JDK to put first on PATH for this EDT, or None when EDT will find a suitable one itself.

    1cedtcli started without `-vm` takes java from PATH, and when that java is older than the
    `-Dosgi.requiredJavaVersion` of 1cedt.ini, EDT stops with a modal "Provided Java does not
    match the required version" dialog nobody sees on a headless start. The 1C launcher passes the
    JDK on its own command line and leaves the ini without `-vm`, so an EDT it installed starts
    fine from the launcher and not from here. Candidates: JAVA_HOME, then the JDK components the
    1C installer keeps next to EDT, the required feature version first.
    """
    environ = os.environ if environ is None else environ
    required = _required_java(edt_dir)
    if required is None:
        return None
    current = _path_java(environ)
    if current and current[1] is not None and current[1] >= required:
        return None
    home = _env(environ, "JAVA_HOME").strip()
    if home and _java_launcher(Path(home)) and (_java_major(Path(home)) or 0) >= required:
        return Path(home)
    programs = _program_files(environ)
    if not programs:
        return None
    suitable = []
    for candidate in (Path(programs) / "1C" / "1CE" / "components").glob("*jdk*"):
        major = _java_major(candidate)
        if major is not None and major >= required and _java_launcher(candidate):
            suitable.append((major != required, -major, candidate.name, candidate))
    return min(suitable)[3] if suitable else None


def java_problem(edt_dir: Path, environment) -> str | None:
    """Why EDT would stop at its Java version dialog in this environment, or None.

    The dialog is modal, and on a headless start nobody sees it: the start hangs instead of
    failing. The check speaks only when the outcome is known - the ini names no `-vm`, requires
    a version, and the java on PATH reports an older one. Pass the environment the EDT process
    gets, after with_edt_java.
    """
    required = _required_java(edt_dir)
    current = _path_java(environment) if required is not None else None
    if not current or current[1] is None or current[1] >= required:
        return None
    home, major = current
    return (f"EDT in {edt_dir} requires Java {required}, but the java on PATH is Java {major} ({home}), "
            f"and no JDK {required} or newer was found in JAVA_HOME or among the JDK components of "
            f"the 1C installer. Set JAVA_HOME to such a JDK, or name it with -vm in 1cedt.ini.")


def with_edt_java(environment: dict, edt_dir: Path) -> dict:
    """Use the replacement JDK for both PATH and JAVA_HOME in the EDT process."""
    home = edt_java(edt_dir, environment)
    if home is None:
        return environment
    changed = dict(environment)
    key = _env_key(environment, "PATH")
    changed[key] = str(home / "bin") + os.pathsep + _env(environment, "PATH")
    changed[_env_key(environment, "JAVA_HOME")] = str(home)
    return changed


def plugin_version_gap(live: str | None) -> str | None:
    """A sentence for a plugin on another version than this wrapper; None when they agree.

    They update separately, and nothing else compares them: a 0.34.1 wrapper talked to a 0.11.2
    plugin without a word.
    A wrapper post-release (`0.34.1.post1`) still belongs to the plugin's `0.34.1`.
    """
    if not live or __version__ == live or __version__.startswith(f"{live}."):
        return None
    return (f"the plugin running in EDT is {live}, this wrapper is {__version__} - "
            "run edt-bridge-mcp self-update and restart EDT to put both on one version")


def _find_dropins() -> Path | None:
    edt_dir = (os.environ.get("EDT_BRIDGE_EDT_DIR") or "").strip()
    if edt_dir:
        d = Path(edt_dir) / "dropins"
        return d if d.parent.exists() else None
    if os.name == "nt":
        for edt in windows_installs():
            if (edt / "1cedtcli.exe").exists() or (edt / "1cedt.exe").exists():
                return edt / "dropins"
    return None


def purge_stale_jars(dropins: Path | None, emit=log, *, keep: Path | None = None,
                     keep_newer: bool = False) -> int:
    """Remove all edt-bridge jars except the selected one, or keep the newest by default.

    Two copies of the same bundle can make Equinox load the wrong version.
    keep_newer also preserves jars delivered after the caller selected the one to keep."""
    if not dropins or not dropins.is_dir():
        return 0
    jars = sorted(dropins.glob(JAR_PREFIX + "*.jar"), key=lambda p: p.name)
    if not jars:
        return 0
    if keep is None:
        keep = jars[-1]
    removed = 0
    for old in jars:
        if old == keep or (keep_newer and old.name > keep.name):
            continue
        try:
            old.unlink()
            removed += 1
        except OSError:
            emit(f"stale jar is locked (a running EDT?): {old.name} – remove it after a restart")
    if removed:
        emit(f"purged {removed} stale jar(s) from dropins, kept {keep.name}")
    return removed


def installed_jar(dropins: Path | None = None) -> tuple[str, Path] | None:
    """The newest edt-bridge jar in dropins as (version, path), or None when there is none.

    The version is the part of the file name after the bundle id - `0.24.0.202609090627`, the
    release plus the build timestamp. It is what EDT will load NEXT time it starts, which is not
    necessarily what the bridge answering right now is running.
    """
    dropins = dropins if dropins is not None else _find_dropins()
    if not dropins or not dropins.is_dir():
        return None
    jars = sorted(dropins.glob(JAR_PREFIX + "*.jar"), key=lambda p: p.name)
    if not jars:
        return None
    return jars[-1].name[len(JAR_PREFIX):-len(".jar")], jars[-1]


def running_bridge_version() -> str | None:
    """The version of the bridge answering right now; None when none is up (or it will not say).

    Imported where it is used: the wrapper must stay importable without a bridge, and the module
    graph runs the other way round (server imports cli, cli imports this).
    """
    try:
        from .server import Backend

        status = Backend().status()
    except Exception:  # a bridge that is down is not an error here, it is the answer
        return None
    return (status or {}).get("version")


def has_jar(dropins: Path | None, emit=log) -> bool:
    """Whether an edt-bridge plugin jar is present. Also collapses dropins to a single newest jar,
    so a stale copy next to the current one never gets loaded by mistake."""
    if not dropins:
        return False
    purge_stale_jars(dropins, emit=emit)
    return any(dropins.glob(JAR_PREFIX + "*.jar"))


def _placement_failure(exc: OSError) -> str:
    """Why the jar did not reach dropins. Under Program Files that takes administrator rights, and
    a running EDT holds its jar open - both surface as a bare access error."""
    message = f"cannot place the jar into dropins: {exc}"
    if os.name == "nt" and isinstance(exc, PermissionError):
        message += " - close EDT and run edt-bridge-mcp self-update --jar-only as administrator"
    return message


@contextlib.contextmanager
def _staging_files(directory: Path):
    """Yield a maker of temporary files right in ``directory``; whatever is left goes on exit.

    Files, not a temporary directory. Since CVE-2024-4030, `mkdtemp` gives its directory a
    protected DACL for SYSTEM, Administrators and the owner only. A file made inside takes those
    entries and keeps them through the rename, so a jar delivered by an elevated self-update could
    not be read by EDT started without elevation. A file made in dropins itself takes the
    permissions of dropins, like a copied jar. The `.part` suffix keeps Equinox from taking it for
    a plugin, and the rename stays on one filesystem."""
    made: list[Path] = []

    def make() -> Path:
        path = directory / f".edtbridge-{uuid.uuid4().hex}.part"
        # Use standard file creation permissions, including the process umask on POSIX.
        with path.open("xb"):
            made.append(path)
        return path

    try:
        yield make
    finally:
        for path in made:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)


def _dacl_protected(path: Path) -> bool | None:
    """Whether the DACL of ``path`` is protected, that is, takes no entries from its folder.

    None off Windows, or when Windows does not answer. A jar in dropins needs the entries of its
    folder: under Program Files they are what lets Users read it."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32")
    descriptor, dacl = ctypes.c_void_p(), ctypes.c_void_p()
    se_file_object, dacl_security_information, se_dacl_protected = 1, 0x4, 0x1000
    if advapi32.GetNamedSecurityInfoW(str(path), se_file_object, dacl_security_information,
                                      None, None, ctypes.byref(dacl), None,
                                      ctypes.byref(descriptor)):
        return None
    try:
        control, revision = wintypes.WORD(), wintypes.DWORD()
        if not advapi32.GetSecurityDescriptorControl(descriptor, ctypes.byref(control),
                                                     ctypes.byref(revision)):
            return None
        return bool(control.value & se_dacl_protected)
    finally:
        ctypes.WinDLL("kernel32").LocalFree(descriptor)


def _unreadable_jar(jar: Path) -> str:
    # "without administrator rights" is spelled out: a user ran icacls in an elevated console and
    # started EDT from the same console, which put EDT on the configuration under Program Files.
    return (f"{jar} does not take the permissions of dropins: EDT started without administrator "
            f'rights cannot read it, and the bridge does not load. Run icacls "{jar}" /reset as '
            "administrator, then start EDT once with -clean from a console without administrator "
            "rights")


def _repair_permissions(jar: Path, emit) -> bool:
    """Give ``jar`` the permissions of its folder by writing it again beside itself.

    A jar an older self-update left behind keeps the protected DACL of the temporary directory it
    was downloaded to - and an update from such a version installs the new jar with the old code,
    before it replaces the wrapper. The same bytes written to a new file in dropins take the
    permissions of the folder, the way a download is staged now. It takes the rights that wrote
    dropins, which an elevated self-update has; without them nothing changes."""
    try:
        with _staging_files(jar.parent) as stage:
            copy = stage()
            with open(jar, "rb") as source, open(copy, "wb") as target:
                shutil.copyfileobj(source, target)
            if _dacl_protected(copy):
                return False
            copy.replace(jar)
    except OSError:
        return False
    emit(f"{jar.name} now takes the permissions of dropins")
    return True


def install_latest_jar(dropins: Path, emit=log, *, version: str | None = None) -> bool:
    """Install a release jar in dropins. Use the latest release when no version is given."""
    url = RELEASES_LATEST if version is None else RELEASES_BY_TAG.format(version=version)
    requested = "the latest GitHub release" if version is None else f"GitHub release v{version}"
    emit(f"querying {requested}...")
    try:
        release = _fetch_json(url)
    except (OSError, ValueError) as exc:
        emit(f"cannot query {requested}: {exc}")
        return False
    assets = release.get("assets") or []
    jar_prefix = JAR_PREFIX if version is None else f"{JAR_PREFIX}{version}."
    jar_asset = next((a for a in assets if a.get("name", "").startswith(jar_prefix)
                      and a.get("name", "").endswith(".jar")), None)
    sums_asset = next((a for a in assets if a.get("name") == "SHA256SUMS.txt"), None)
    if jar_asset is None:
        emit(f"{requested} has no matching plugin jar")
        return False
    try:
        dropins.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        emit(_placement_failure(exc))
        return False

    name = jar_asset["name"]
    target = dropins / name
    installed = installed_jar(dropins) if version is None and target.exists() else None
    if installed is not None:
        # Keep the newest local copy only after checking the jar cleanup will retain.
        _, retained = installed
        if _dacl_protected(retained) and not _repair_permissions(retained, emit):
            emit(_unreadable_jar(retained))
            return False
        purge_stale_jars(dropins, emit, keep=retained, keep_newer=True)
        emit(f"jar already present: {retained.name}")
        return True

    emit(f"downloading {name} ({jar_asset.get('size', 0)} bytes)...")
    with _staging_files(dropins) as stage:
        try:
            tmp = stage()
        except OSError as exc:
            emit(_placement_failure(exc))
            return False
        try:
            _download(jar_asset["browser_download_url"], tmp)
        except OSError as exc:
            emit(f"download failed: {exc}")
            return False

        expected = None
        if sums_asset is not None:
            try:
                sums_tmp = stage()
                _download(sums_asset["browser_download_url"], sums_tmp)
                for line in sums_tmp.read_text(encoding="utf-8").splitlines():
                    parts = line.split()
                    # sha256sum dist/<jar> writes the path with its dist/ prefix.
                    if len(parts) >= 2 and parts[-1].lstrip("*").rsplit("/", 1)[-1] == name:
                        expected = parts[0].lower()
            except (OSError, UnicodeError) as exc:
                emit(f"could not read release checksums: {exc}")

        if expected is None:
            if version is not None:
                emit(f"no checksum available for {name}; the installed jars were left in place")
                return False
            if sums_asset is not None:
                emit("no checksum available for the jar; proceeding unverified")
        else:
            actual = _sha256(tmp)
            if expected != actual:
                emit(f"checksum mismatch for {name}: expected {expected}, got {actual}")
                return False
            emit("checksum verified")

        if _dacl_protected(tmp):
            emit(f"the downloaded {name} does not take the permissions of dropins; "
                 "the installed jars were left in place")
            return False

        try:
            tmp.replace(target)
        except OSError as exc:
            emit(_placement_failure(exc))
            return False

    purge_stale_jars(dropins, emit, keep=target)
    emit(f"installed {name} into {dropins}")
    return version is None or not any(p != target for p in dropins.glob(JAR_PREFIX + "*.jar"))


_BRIDGE_JAR = re.compile(re.escape(JAR_PREFIX) + r"[0-9][\w.+-]*?\.jar")


def _java_hash(text: str) -> int:
    """Java's String.hashCode of ``text``, made positive the way Equinox does it."""
    units = text.encode("utf-16-le")
    code = 0
    for i in range(0, len(units), 2):
        code = (31 * code + int.from_bytes(units[i:i + 2], "little")) & 0xFFFFFFFF
    return abs(code - (1 << 32) if code >= 1 << 31 else code)


def _user_configurations(edt_dir: Path) -> list[Path]:
    """The configurations Equinox keeps for ``edt_dir`` under ~/.eclipse.

    EDT that cannot write to its install directory (under Program Files, started without
    elevation) keeps its configuration in ``~/.eclipse/<product>_<version>_<hash>_<os>_<ws>_<arch>``,
    where the hash is that of the canonical install path (EquinoxLocations). Matching the hash
    leaves out the areas of other EDT installs, which register jars of their own."""
    try:
        install = str(edt_dir.resolve())
        areas = Path.home() / ".eclipse"
    except (OSError, RuntimeError):
        return []
    return sorted(areas.glob(f"*_{_java_hash(install)}_*/configuration"))


def _configuration_lines(path: Path, emit, encoding: str = "utf-8-sig") -> list[str]:
    try:
        return path.read_text(encoding=encoding).splitlines()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError) as error:
        emit(f"could not inspect Equinox configuration {path}: {error}")
        return []


def _last_start(configuration: Path) -> float | None:
    """When an EDT last started with this configuration, or None if none has: Equinox rewrites
    its file table under org.eclipse.osgi/.manager on every start."""
    try:
        return max((entry.stat().st_mtime for entry in
                    (configuration / "org.eclipse.osgi" / ".manager").iterdir()), default=None)
    except OSError:
        return None


def _pinned_file(location: str, base: Path) -> Path:
    """The file a bundles.info location names: a file: URL, or a path relative to the install."""
    if location.startswith("file:"):
        return Path(urllib.request.url2pathname(urllib.parse.urlparse(location).path))
    return base / location


def _awaits_start(configuration: Path, pinned_version: str, location: str, version: str,
                  jar: Path) -> bool:
    """Whether an entry for the replaced jar is what EDT itself rewrites on its next start.

    It is when the entry names another version, its jar is gone from dropins and no EDT has
    started with the configuration since the new jar came. On 18.11.2026 EDT rewrote such an
    entry from 0.49.0 to 0.50.0 on its first start after self-update. An entry of the same
    version under another file name it keeps, and the bridge then does not load; an entry still
    there after a start is the same failure."""
    if pinned_version == version or _pinned_file(location, jar.parent.parent).exists():
        return False
    try:
        state = jar.stat()
    except OSError:
        return False
    started = _last_start(configuration)
    return started is None or started < max(state.st_mtime, state.st_ctime)


def warn_stale_configurations(dropins: Path, emit=log, note=None) -> None:
    """Report pinned Equinox entries in known configurations without changing a running EDT.

    An entry of the install or workspace configuration that EDT rewrites on its next start goes
    to ``note`` (``emit`` by default): right after self-update that is the usual state, not a
    fault. The per-user configuration of the install is read as well: a start of EDT without
    elevation that found it still registering a replaced jar came up without simpleconfigurator,
    an empty EDT. Its `config.ini` is read too, since in that state `osgi.bundles` named the jar
    itself."""
    note = note or emit
    installed = installed_jar(dropins)
    if installed is None:
        return
    version, jar = installed
    configurations = [dropins.parent / "configuration"]
    workspace = (os.environ.get("EDT_BRIDGE_WORKSPACE") or "").strip()
    if workspace:
        configurations.append(Path(workspace) / "eclipsecfg")
    user = _user_configurations(dropins.parent)
    for configuration in configurations + user:
        info = configuration / "org.eclipse.equinox.simpleconfigurator" / "bundles.info"
        stale = []
        for row in _configuration_lines(info, emit):
            fields = row.split(",")
            if len(fields) < 3 or fields[0] != "io.github.keyfire.edtbridge":
                continue
            if fields[1] != version or jar.name not in fields[2]:
                if configuration not in user and _awaits_start(configuration, fields[1], fields[2],
                                                               version, jar):
                    note(f"{info} still registers {fields[1]} at {fields[2]}: EDT has not started "
                         f"with this configuration since {jar.name} was installed, and it rewrites "
                         f"the entry on its next start. After that start, edt-bridge-mcp doctor "
                         f"shows {version} registered.")
                    continue
                stale.append((info, f"{fields[1]} at {fields[2]}"))
        if configuration not in user:
            for source, pinned in stale:
                emit(f"stale Equinox configuration: {source} pins {pinned}, "
                     f"but dropins contains {version} ({jar}). Stop the EDT using this "
                     "configuration and reconcile its edt-bridge bundles.info entry with the "
                     "installed jar before restarting; copying a jar into dropins is insufficient.")
            continue
        ini = configuration / "config.ini"
        start_list = "\n".join(_configuration_lines(ini, emit, "latin-1")).replace("\\:", ":")
        stale += [(ini, name) for name in _BRIDGE_JAR.findall(start_list) if name != jar.name]
        for source, pinned in stale:
            emit(f"stale Equinox configuration: {source} still registers {pinned}, but dropins "
                 f"contains {jar.name}. Close EDT and start it once with -clean, without "
                 "administrator rights, so that this configuration takes up the new jar.")


def _elevated() -> bool:
    """Whether this process runs with an elevated administrator token on Windows."""
    if os.name != "nt":
        return False
    import ctypes

    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def update_jar(version: str | None = None) -> bool:
    dropins = _find_dropins()
    if dropins is None:
        log("EDT dropins not found – set EDT_BRIDGE_EDT_DIR to the EDT install directory "
            "(the folder with 1cedtcli and dropins)")
        return False
    ok = install_latest_jar(dropins, version=version)
    if ok:
        warn_stale_configurations(dropins)
        log("a running EDT (GUI or headless) keeps the old code until restarted")
        # Named, not just warned about: the running bridge answered 0.21.0 while 0.22.0 lay in
        # dropins, and nothing said so - the session went on believing it ran the new code.
        jar, live = installed_jar(dropins), running_bridge_version()
        if jar and live and not jar[0].startswith(live):
            log(f"the bridge answering now is {live}, the jar in dropins is {jar[0]} - "
                f"restart EDT (edt-bridge-mcp shutdown) to run it")
    # Also after a failed step: that is when the next command typed into this console is the
    # one that starts EDT.
    if _elevated():
        log("this console runs as administrator: start EDT from a console without "
            "administrator rights. An elevated EDT keeps its configuration in the install "
            "directory, and the next start without elevation may reset the configuration "
            "it keeps in ~/.eclipse")
    return ok


# Where the wrapper's files come from. The simple index (PEP 691) is served straight from the
# upload, while the JSON metadata below is a cache that lags behind a release by minutes - see
# `_wheel_url`. The JSON is kept as the fallback for an index that does not speak PEP 691.
PYPI_SIMPLE = "https://pypi.org/simple/edt-bridge-mcp/"
PYPI_VERSION = "https://pypi.org/pypi/edt-bridge-mcp/{version}/json"
PYPI_LATEST = "https://pypi.org/pypi/edt-bridge-mcp/json"
# The same URL answers an HTML page unless JSON is asked for by name.
SIMPLE_ACCEPT = "application/vnd.pypi.simple.v1+json"

# What belongs to this wheel inside site-packages. The exes in Scripts are deliberately absent:
# they are what a running client holds, and they do not need replacing - the stub launches whatever
# code is in site-packages next time.
_OWNED_PATTERNS = ("edt_bridge_mcp", "edt_bridge_mcp-*.dist-info")


def _site_packages() -> Path:
    """Directory this package is installed into (site-packages in a real install)."""
    return Path(__file__).resolve().parent.parent


def _ensure_regular_install(site: Path) -> None:
    """Refuse an editable install - unpacking a wheel over a checkout would wreck the repository."""
    if site.name.lower() not in ("site-packages", "dist-packages"):
        raise _UpdateError(
            f"the package is imported from {site} - that is an editable install from a checkout; "
            "update it with git instead"
        )


class _UpdateError(RuntimeError):
    """Wrapper-update failure; the text is shown to the user as it is."""


def _simple_files() -> list[dict]:
    """Files from the Simple API, with filename, URL, version and yanked status.

    Return an empty list if the index cannot be read as JSON. Keep yanked entries
    so their status can take precedence over a cached response from the JSON API.
    """
    request = urllib.request.Request(PYPI_SIMPLE, headers={"Accept": SIMPLE_ACCEPT})
    try:
        def _once() -> dict:
            with urllib.request.urlopen(request, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))

        data = _with_http_retry(_once)
    except (OSError, ValueError):
        return []
    files = []
    for item in data.get("files") or []:
        name, url = str(item.get("filename") or ""), str(item.get("url") or "")
        if not name or not url:
            continue
        version = _version_of(name)
        if version:
            files.append({"filename": name, "url": url, "version": version,
                          "yanked": bool(item.get("yanked"))})
    return files


def _version_of(filename: str) -> str:
    """Version segment of a distribution file name; "" when the name is not one of ours."""
    for suffix in (".whl", ".tar.gz", ".zip"):
        if filename.lower().endswith(suffix):
            parts = filename[: -len(suffix)].split("-")
            return parts[1] if len(parts) > 1 else ""
    return ""


def _release_key(version: str) -> tuple[tuple[int, ...], int] | None:
    """Sort key of a plain release (`0.11.1` -> `((0, 11, 1), 0)`); None for anything else.

    Deliberately narrow: only digits and an optional `.postN` are ranked, so a pre-release or a
    dev build can never be picked as the latest version by accident.
    """
    head, _, post = version.partition(".post")
    if post and not post.isdigit():
        return None
    parts = head.split(".")
    if not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts), int(post or 0)


def _latest_release(files: list[dict]) -> str:
    """The newest plain release among the files; "" when none of them ranks."""
    ranked = []
    for version in {item["version"] for item in files if item["filename"].lower().endswith(".whl")}:
        key = _release_key(version)
        if key is not None:
            ranked.append((key, version))
    return max(ranked)[1] if ranked else ""


def _wheel_url(version: str | None) -> tuple[str, str]:
    """URL and exact version of the py3-none-any wheel on PyPI (latest, or the one asked for).

    Read the Simple API first because the project JSON metadata can lag after an upload.
    Fall back to JSON if the index does not provide a matching wheel. For a requested version,
    query that version directly so a lagging index does not prevent the update.
    """
    files = _simple_files()
    if files:
        available = [item for item in files if not item["yanked"]]
        target = version or _latest_release(available)
        entries = [
            item for item in files
            if item["version"] == target and item["filename"].endswith("-py3-none-any.whl")
        ]
        for item in entries:
            if not item["yanked"]:
                return item["url"], target
        if version is not None and entries:
            raise _UpdateError(f"the wheel for edt-bridge-mcp {version} is yanked on PyPI")
    url = PYPI_VERSION.format(version=version) if version else PYPI_LATEST
    try:
        data = _fetch_json(url)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise _UpdateError("no such version on PyPI" if version
                               else "edt-bridge-mcp is not on PyPI yet") from error
        raise _UpdateError(f"PyPI answered {error.code}") from error
    except OSError as error:
        raise _UpdateError(f"could not reach PyPI: {error}") from error
    resolved = data["info"]["version"]
    if version is not None and resolved != version:
        raise _UpdateError(f"PyPI returned {resolved} for requested version {version}")
    for entry in data["urls"]:
        if entry["filename"].endswith("-py3-none-any.whl") and not entry.get("yanked"):
            return entry["url"], resolved
    raise _UpdateError(f"PyPI has no wheel for edt-bridge-mcp {resolved}")


def _clear_owned(site: Path) -> None:
    for pattern in _OWNED_PATTERNS:
        for path in site.glob(pattern):
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)


def _checkout_version(package_dir: Path) -> str:
    """The __version__ literal of a checkout, without importing it."""
    match = re.search(r'__version__\s*=\s*"([^"]+)"',
                      (package_dir / "__init__.py").read_text(encoding="utf-8"))
    return match.group(1) if match else "unknown"


def _install_from_checkout(site: Path, checkout: str) -> str:
    """Copy the package straight out of a checkout - no build backend needed to try a local build."""
    source = Path(checkout).expanduser().resolve()
    # The REPOSITORY root is what one naturally passes - the wrapper lives in its python/
    # subdirectory, and demanding that suffix turned an obvious command into a second attempt.
    candidates = (source / "src" / "edt_bridge_mcp",
                  source / "edt_bridge_mcp",
                  source / "python" / "src" / "edt_bridge_mcp")
    package = next((path for path in candidates if path.is_dir()), None)
    if package is None:
        raise _UpdateError(
            f"no edt_bridge_mcp package under {source} - looked in "
            + ", ".join(str(path.relative_to(source)) for path in candidates)
        )
    version = _checkout_version(package)
    # Only the package tree is replaced; the dist-info stays as installed, so pip metadata will
    # report the released version until a real install happens. __version__ lives in the code, so
    # what the wrapper reports about itself is right either way.
    shutil.rmtree(site / "edt_bridge_mcp", ignore_errors=True)
    shutil.copytree(package, site / "edt_bridge_mcp",
                    ignore=shutil.ignore_patterns("__pycache__"))
    return version


def update_wrapper(source: str | None = None, version: str | None = None) -> bool:
    """Replace the wrapper inside its own environment by unpacking, never through pip.

    pip is not usable for this: pipx 1.15 builds its venvs through uv and a uv-built venv has no pip
    in it at all, and any installer that does have pip wants to rewrite the console script - which a
    running client holds open on Windows. Only files under site-packages are touched; the stub in
    Scripts picks up the new code next time it starts. This is the same shape the sibling tools use.
    """
    try:
        site = _site_packages()
        _ensure_regular_install(site)
        if source:
            installed = _install_from_checkout(site, source)
            log(f"installed edt-bridge-mcp {installed} from {source}")
        else:
            url, target = _wheel_url(version)
            if version is None and target == __version__:
                log(f"already current: edt-bridge-mcp {__version__}")
                return True
            log(f"downloading edt-bridge-mcp {target} from PyPI...")
            try:
                def _download_wheel() -> bytes:
                    with urllib.request.urlopen(url, timeout=600) as resp:
                        return resp.read()

                blob = _with_http_retry(_download_wheel)
            except OSError as error:
                raise _UpdateError(f"could not download the wheel: {error}") from error
            _clear_owned(site)
            with zipfile.ZipFile(BytesIO(blob)) as archive:
                archive.extractall(site)
            installed = target
            log(f"unpacked into {site}: edt-bridge-mcp {__version__} -> {target}")
        _update_pipx_metadata(site, installed)
        log("restart the MCP client (or any running edt-bridge-mcp) to pick up the new code")
        return True
    except _UpdateError as failure:
        log(str(failure))
        return False
    except OSError as failure:
        log(f"could not replace the installed package: {failure}")
        return False


def _update_pipx_metadata(site: Path, version: str) -> None:
    """Keep `pipx list` honest - it reads a version this update would otherwise leave behind."""
    meta = site.parent.parent / "pipx_metadata.json"   # <venv>/Lib/site-packages -> <venv>
    if not meta.is_file():
        return
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        main = data.get("main_package") or {}
        if main.get("package") == "edt-bridge-mcp":
            main["package_version"] = version
            # newline="" keeps the line feeds pipx itself wrote; text mode would hand the file
            # back with every line changed on Windows.
            meta.write_text(json.dumps(data, indent=4), encoding="utf-8", newline="")
            log("updated pipx_metadata.json")
    except (OSError, ValueError):
        pass


# -- wrapper plugins ---------------------------------------------------------------------------

#: Index URL for plugins installed by project name; git installs carry their own source.
PLUGIN_INDEX_ENV = "EDT_BRIDGE_PLUGIN_INDEX"


def _plugin_distributions() -> list:
    """Installed plugin distributions - the ones publishing ``edt_bridge.tools`` entry points."""
    from importlib.metadata import entry_points
    seen, dists = set(), []
    for point in entry_points(group=plugins.TOOLS_GROUP):
        dist = getattr(point, "dist", None)
        if dist is None or dist.name in seen:
            continue
        seen.add(dist.name)
        dists.append(dist)
    return dists


def _plugin_source(dist) -> str | None:
    """pip target that updates this plugin.

    A git install (PEP 610 ``direct_url.json`` with ``vcs_info``) updates from its repository
    URL; an archive URL from that URL; a registry install by project name. None for a local
    directory install - pip would just reinstall the same files, so the answer is "update the
    checkout itself".
    """
    raw = None
    try:
        raw = dist.read_text("direct_url.json")
    except OSError:
        pass
    if raw:
        try:
            direct = json.loads(raw)
        except ValueError:
            direct = {}
        url = str(direct.get("url") or "")
        vcs = (direct.get("vcs_info") or {}).get("vcs")
        if url and vcs:
            return f"{vcs}+{url}"
        if direct.get("dir_info") is not None:
            return None
        if url:
            return url
    return dist.name


def _pip_command(site: Path) -> list[str] | None:
    """How pip reaches this environment.

    ``pipx runpip`` for a pipx venv - it routes through uv on uv-built venvs, which have no pip
    module of their own. Elsewhere the venv's python with ``-m pip``; None when neither route
    exists (the caller reports it).
    """
    venv = site.parent.parent
    if (venv / "pipx_metadata.json").is_file() and shutil.which("pipx"):
        return ["pipx", "runpip", "edt-bridge-mcp", "--"]
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if python.exists():
        return [str(python), "-m", "pip"]
    return None


def _installed_version(site: Path, project: str) -> str:
    """Version of a project by its dist-info directory name; "" when it is not installed.

    Read from the file system, not importlib.metadata: this runs right after a child pip
    changed site-packages, and the metadata finder of the running process may have cached
    the old listing.
    """
    prefix = re.sub(r"[-_.]+", "_", project).lower() + "-"
    for info in site.glob("*.dist-info"):
        if info.name.lower().startswith(prefix):
            return info.name[len(prefix):-len(".dist-info")]
    return ""


def update_plugins(emit=log) -> bool:
    """Update every installed wrapper plugin through pip, reporting each one.

    pip is the right tool HERE, unlike for the wrapper itself: a plugin has no console script
    for a running client to hold open, and pip is what knows how to follow the plugin's own
    source - a git repository for most of them.
    """
    site = _site_packages()
    try:
        _ensure_regular_install(site)
    except _UpdateError as failure:
        emit(str(failure))
        return False
    dists = _plugin_distributions()
    if not dists:
        emit("no wrapper plugins installed - nothing to update")
        return True
    command = _pip_command(site)
    if command is None:
        emit("no pip route into this environment - update the plugins by hand")
        return False
    ok = True
    for dist in dists:
        name, before = dist.name, dist.version
        target = _plugin_source(dist)
        if target is None:
            emit(f"{name} {before}: installed from a local directory - update that checkout instead")
            continue
        argv = command + ["install", "--upgrade", "--no-deps"]
        index = (os.environ.get(PLUGIN_INDEX_ENV) or "").strip()
        if index and target == name:
            argv += ["--index-url", index]
        argv.append(target)
        emit(f"updating {name} {before} from "
             + ("its repository..." if target != name else "the package index..."))
        try:
            # stdin=DEVNULL: pip started from the wrapper would otherwise inherit the
            # stdin the MCP client speaks over, and on Windows it never reaches its own exit.
            result = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=600,
                                    stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as failure:
            emit(f"{name}: update failed - {failure}")
            ok = False
            continue
        if result.returncode != 0:
            tail = (result.stderr or result.stdout or "").strip().splitlines()
            emit(f"{name}: update failed - {tail[-1] if tail else 'pip gave no output'}")
            ok = False
            continue
        after = _installed_version(site, name) or before
        emit(f"{name}: {before} -> {after}"
             + (" (already current)" if after == before else ""))
    if ok:
        emit("restart the MCP client to pick up updated plugin code")
    return ok


# -- the verdict -------------------------------------------------------------------------------

#: Exit code for "the bridge itself is current, an add-on is not" - see :func:`verdict`.
EXIT_ADDON_FAILED = 2

#: The steps that ARE edt-bridge. A wrapper plugin is somebody else's package, installed from
#: somebody else's source, and it failing says nothing about the bridge.
CORE_STEPS = ("plugin jar", "wrapper")


def verdict(steps: list[tuple[str, bool]], emit=log) -> int:
    """Exit code for the steps that ran, and a closing line naming each one's outcome.

    One code for every failure could not answer the question a caller actually has. A release
    where the jar and the wrapper both reached 0.22.0 and only the plugin step failed - its
    source was an unreachable host - exited 1, exactly like a run that updated nothing at all,
    and nothing in the code said which had happened. So the core and the add-ons are graded
    apart: 0 when every step asked for succeeded, 1 when a part of the bridge itself did not
    (or when the failure is all there was), and 2 when the bridge is current and only a wrapper
    plugin is not - a state worth acting on, but not one to fail a deployment over.
    """
    if not steps:
        return 0
    failed = [name for name, ok in steps if not ok]
    done = [name for name, ok in steps if ok]
    if not failed:
        emit("all done: " + ", ".join(done))
        return 0
    emit("failed: " + ", ".join(failed)
         + ("; updated: " + ", ".join(done) if done else "; nothing was updated"))
    if not done or any(name in CORE_STEPS for name in failed):
        return 1
    emit("the bridge itself is up to date - only the add-on above is not (exit "
         f"{EXIT_ADDON_FAILED})")
    return EXIT_ADDON_FAILED


def build_parser() -> argparse.ArgumentParser:
    parser = i18n.ArgumentParser(
        prog="edt-bridge-mcp self-update",
        description=i18n.t("update.description"),
        epilog=i18n.t("update.epilog"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    mode = parser.add_mutually_exclusive_group()
    for option in ("jar-only", "pip-only", "plugins-only"):
        mode.add_argument(f"--{option}", action="store_true", help=i18n.t(f"update.{option}"))
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--from", dest="source", metavar="PATH", help=i18n.t("update.from"))
    source.add_argument("--version", metavar="X.Y.Z", help=i18n.t("update.version"))
    cli.add_connection_flags(parser)
    return parser


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.source is not None:
        if not args.source:
            parser.error(i18n.t("update.empty-source"))
        if args.jar_only or args.plugins_only:
            parser.error(i18n.t("update.source-mode"))
    if args.version is not None:
        if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", args.version):
            parser.error(i18n.t("update.invalid-version"))
        if args.plugins_only:
            parser.error(i18n.t("update.version-mode"))
    return args


def run(args: argparse.Namespace) -> int:
    steps: list[tuple[str, bool]] = []
    if not args.pip_only and not args.plugins_only:
        steps.append(("plugin jar", update_jar(args.version)))
    if not args.jar_only and not args.plugins_only:
        steps.append(("wrapper", update_wrapper(source=args.source, version=args.version)))
    if not args.jar_only and not args.pip_only:
        steps.append(("wrapper plugins", update_plugins()))
    return verdict(steps)
