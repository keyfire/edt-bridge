"""Export the packaged offline catalog from compiled Java descriptors, without starting EDT."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "python/src/edt_bridge_mcp"

_JAVA_VERSION_RE = re.compile(r'^JAVA_VERSION="(?:1\.)?([0-9]+)', re.M)
_JAVAC_VERSION_RE = re.compile(r"\bjavac\s+(?:1\.)?([0-9]+)")
_REQUIRED_JAVA_RE = re.compile(r"^\s*-Dosgi\.requiredJavaVersion=([0-9]+)\s*$", re.M)
_CLASS_MAGIC = b"\xca\xfe\xba\xbe"
_MCP_SERVER_CLASS = "io.github.keyfire.edtbridge.mcp.McpServer"
_MCP_SERVER_RELPATH = Path("io/github/keyfire/edtbridge/mcp/McpServer.class")


def _suffix() -> str:
    return ".exe" if os.name == "nt" else ""


def _class_java_level(header: bytes) -> int | None:
    """Java feature level from the 8-byte header of a .class file (major 61 -> Java 17)."""
    if len(header) < 8 or header[:4] != _CLASS_MAGIC:
        return None
    major = (header[6] << 8) | header[7]
    return major - 44 if major >= 45 else None


def detect_pool_java_level(pool: Path) -> int | None:
    """Read the class-file Java level of EDT's core bundle in the p2 plugin pool."""
    if not pool.is_dir():
        return None
    candidates = sorted(
        (p for p in pool.glob("com._1c.g5.v8.dt.core_*.jar")
         if re.match(r"^com\._1c\.g5\.v8\.dt\.core_\d", p.stem)),
        key=lambda p: p.name,
        reverse=True,
    )
    for jar in candidates:
        try:
            with zipfile.ZipFile(jar) as zf:
                for name in zf.namelist():
                    if not name.endswith(".class"):
                        continue
                    with zf.open(name) as stream:
                        level = _class_java_level(stream.read(8))
                    if level is not None:
                        return level
        except (OSError, zipfile.BadZipFile):
            continue
    return None


def detect_classes_java_level(classes_dir: Path) -> int | None:
    """Read the highest class-file Java level among compiled bridge classes (best-effort)."""
    if not classes_dir.is_dir():
        return None
    highest: int | None = None
    for path in classes_dir.rglob("*.class"):
        try:
            with open(path, "rb") as stream:
                level = _class_java_level(stream.read(8))
        except OSError:
            continue
        if level is not None and (highest is None or level > highest):
            highest = level
        if highest is not None and highest >= 25:
            break
    return highest


def detect_edt_required_java(environ=os.environ) -> int | None:
    """Read -Dosgi.requiredJavaVersion from installed EDT 1cedt.ini files if present."""
    dirs: list[Path] = []
    edt_dir = (environ.get("EDT_BRIDGE_EDT_DIR") or "").strip()
    if edt_dir:
        dirs.append(Path(edt_dir))
    if os.name == "nt":
        local = (environ.get("LOCALAPPDATA") or "").strip()
        if local:
            base = Path(local) / "1C" / "1cedtstart" / "installations"
            if base.is_dir():
                dirs.extend(inst / "1cedt" for inst in sorted(base.glob("*"), reverse=True))
        for pf in _windows_program_files(environ):
            comp = Path(pf) / "1C" / "1CE" / "components"
            if comp.is_dir():
                dirs.extend(sorted(comp.glob("1c-edt-[0-9]*"), reverse=True))
    for folder in dirs:
        ini = folder / "1cedt.ini"
        try:
            text = ini.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = _REQUIRED_JAVA_RE.search(text)
        if match:
            return int(match.group(1))
    return None


def required_java_level(pool: Path, classes_dir: Path, environ=os.environ) -> int:
    """Minimum JDK feature version needed to compile and run ExportToolCatalog against the pool."""
    levels = [17]
    for found in (
        detect_pool_java_level(pool),
        detect_classes_java_level(classes_dir),
        detect_edt_required_java(environ),
    ):
        if found is not None:
            levels.append(found)
    return max(levels)


def java_major(home: Path) -> int | None:
    """Feature version of a JDK home from its release file, falling back to javac -version."""
    try:
        text = (home / "release").read_text(encoding="utf-8", errors="replace")
        match = _JAVA_VERSION_RE.search(text)
        if match:
            return int(match.group(1))
    except OSError:
        pass
    javac = home / "bin" / ("javac" + _suffix())
    if not javac.is_file():
        return None
    try:
        res = subprocess.run(
            [str(javac), "-version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10, check=False, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    combined = f"{res.stdout}\n{res.stderr}"
    match = _JAVAC_VERSION_RE.search(combined)
    return int(match.group(1)) if match else None


def _has_java_and_javac(home: Path) -> bool:
    suf = _suffix()
    return (home / "bin" / ("java" + suf)).is_file() and (home / "bin" / ("javac" + suf)).is_file()


def _registry_program_files() -> str:
    if os.name != "nt":
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion") as key:
            return str(winreg.QueryValueEx(key, "ProgramFilesDir")[0])
    except OSError:
        return ""


def _windows_program_files(environ=os.environ) -> list[str]:
    seen: list[str] = []
    for raw in (environ.get("ProgramFiles"), environ.get("ProgramW6432"), _registry_program_files()):
        val = (raw or "").strip()
        if val and val not in seen:
            seen.append(val)
    return seen


def _jdk_search_roots(environ=os.environ) -> list[Path]:
    roots: list[Path] = []
    if os.name == "nt":
        for pf in _windows_program_files(environ):
            base = Path(pf)
            roots.extend([
                base / "1C" / "1CE" / "components",
                base / "Java",
                base / "Eclipse Adoptium",
                base / "Microsoft" / "jdk",
                base / "BellSoft",
                base / "Zulu",
            ])
        local = (environ.get("LOCALAPPDATA") or "").strip()
        if local:
            roots.append(Path(local) / "Programs" / "Eclipse Adoptium")
    else:
        roots.extend([
            Path("/opt/1C/1CE/components"),
            Path("/usr/lib/jvm"),
            Path("/Library/Java/JavaVirtualMachines"),
        ])
    return roots


def _iter_candidate_jdks(environ=os.environ) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for root in _jdk_search_roots(environ):
        if not root.is_dir():
            continue
        try:
            children = sorted(root.iterdir(), key=lambda p: p.name, reverse=True)
        except OSError:
            continue
        for child in children:
            if not child.is_dir():
                continue
            home = child / "Contents" / "Home" if (child / "Contents" / "Home").is_dir() else child
            if _has_java_and_javac(home) and home not in seen:
                seen.add(home)
                found.append(home)
    return found


def resolve_jdk(
    jdk_home: Path | None,
    required_level: int,
    environ=os.environ,
) -> tuple[str, str]:
    """Locate (java, javac) executables meeting required_level, auto-selecting EDT's JDK when needed."""
    suf = _suffix()

    def pair(home: Path) -> tuple[str, str]:
        return str(home / "bin" / ("java" + suf)), str(home / "bin" / ("javac" + suf))

    if jdk_home is not None:
        if not _has_java_and_javac(jdk_home):
            raise RuntimeError(f"java and javac were not found under --jdk-home {jdk_home}")
        major = java_major(jdk_home)
        if major is not None and major < required_level:
            raise RuntimeError(
                f"JDK {jdk_home} is Java {major}, but Java {required_level}+ is required for the EDT pool"
            )
        return pair(jdk_home)

    # 1. JAVA_HOME if compatible
    env_home = (environ.get("JAVA_HOME") or "").strip()
    if env_home:
        candidate = Path(env_home)
        if _has_java_and_javac(candidate):
            major = java_major(candidate)
            if major is not None and major >= required_level:
                return pair(candidate)

    # 2. PATH if compatible
    path_env = environ.get("PATH")
    path_java = shutil.which("java", path=path_env)
    path_javac = shutil.which("javac", path=path_env)
    if path_java and path_javac:
        home = Path(path_javac).resolve().parent.parent
        major = java_major(home)
        if major is not None and major >= required_level:
            return path_java, path_javac

    # 3. Installed EDT / vendor JDKs (prefer exact required_level, then highest >= required_level)
    suitable: list[tuple[bool, int, str, Path]] = []
    for candidate in _iter_candidate_jdks(environ):
        major = java_major(candidate)
        if major is not None and major >= required_level:
            suitable.append((major != required_level, -major, candidate.name, candidate))
    if suitable:
        chosen = min(suitable)[3]
        return pair(chosen)

    raise RuntimeError(
        f"JDK {required_level}+ with javac is required to read the EDT pool, "
        "and none was found in JAVA_HOME, PATH, or 1C/vendor JDK installations. "
        f"Pass --jdk-home <path to JDK {required_level}+> or set JAVA_HOME."
    )


def _has_compiled_bridge_classes(classes: Path) -> bool:
    """True when compiled bridge classes (including McpServer) exist in a directory or jar."""
    if (classes / _MCP_SERVER_RELPATH).is_file():
        return True
    if classes.is_file() and classes.suffix.lower() == ".jar":
        try:
            with zipfile.ZipFile(classes) as zf:
                return _MCP_SERVER_RELPATH.as_posix() in zf.namelist()
        except (OSError, zipfile.BadZipFile):
            return False
    return False


def _missing_classes_message(classes: Path) -> str:
    return (
        f"Compiled Java bridge classes were not found in {classes} "
        f"(missing {_MCP_SERVER_CLASS}).\n"
        "Compile the plugin classes first (for example in a fresh worktree):\n"
        "  Windows:       .\\scripts\\build-nomaven.ps1\n"
        "  Linux / macOS: ./scripts/build-nomaven.sh\n"
        "Or pass --classes <dir> pointing to an existing compiled build/bin directory."
    )


def _run_tool(cmd: list[str], label: str, *, classes_dir: Path | None = None) -> int:
    try:
        res = subprocess.run(
            cmd,
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        print(f"failed to start {label}: {exc}", file=sys.stderr)
        return 1
    stdout = getattr(res, "stdout", None) or ""
    stderr = getattr(res, "stderr", None) or ""
    if res.returncode != 0:
        combined = f"{stdout}\n{stderr}"
        if (
            label == "java"
            and "ClassNotFoundException" in combined
            and _MCP_SERVER_CLASS in combined
        ):
            print(_missing_classes_message(classes_dir or (ROOT / "build/bin")), file=sys.stderr)
            return res.returncode
        if stdout:
            sys.stdout.write(stdout)
        if stderr:
            sys.stderr.write(stderr)
        print(f"{label} failed with exit code {res.returncode}", file=sys.stderr)
        return res.returncode
    if stdout:
        sys.stdout.write(stdout)
    if stderr:
        sys.stderr.write(stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk-home", type=Path)
    parser.add_argument("--pool", type=Path, default=Path.home() / ".p2/pool/plugins")
    parser.add_argument("--classes", type=Path, default=ROOT / "build/bin")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    if not _has_compiled_bridge_classes(args.classes):
        print(_missing_classes_message(args.classes), file=sys.stderr)
        return 1

    level = required_java_level(args.pool, args.classes)
    try:
        java_exe, javac_exe = resolve_jdk(args.jdk_home, level)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="edt-bridge-catalog-") as temporary:
        folder = Path(temporary)
        rc = _run_tool(
            [javac_exe, "--release", "17", "-encoding", "UTF-8", "-d", str(folder),
             str(ROOT / "scripts/ExportToolCatalog.java")],
            "javac",
        )
        if rc != 0:
            return rc
        classpath = os.pathsep.join((str(folder), str(args.classes), str(args.pool / "*")))
        output = folder / "tools.json"
        rc = _run_tool(
            [java_exe, "-Dlog4j.defaultInitOverride=true", "-cp", classpath,
             "ExportToolCatalog", str(output)],
            "java",
            classes_dir=args.classes,
        )
        if rc != 0:
            return rc
        if not output.is_file():
            print("ExportToolCatalog did not produce tools.json", file=sys.stderr)
            return 1
        try:
            catalog = json.loads(output.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"invalid tools.json output: {exc}", file=sys.stderr)
            return 1

    version = re.search(r'__version__ = "([^"]+)"',
                        (PACKAGE / "__init__.py").read_text(encoding="utf-8")).group(1)
    manifest = (ROOT / "io.github.keyfire.edtbridge/META-INF/MANIFEST.MF").read_text(encoding="utf-8")
    if not re.search(r"Bundle-Version: " + re.escape(version) + r"\.qualifier", manifest):
        print("the wrapper and plugin manifest versions differ", file=sys.stderr)
        return 1
    catalog["version"] = version
    text = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
    target = PACKAGE / "tool_catalog.json"
    if args.check:
        if not target.is_file() or target.read_text(encoding="utf-8") != text:
            print("The packaged tool catalog differs from the compiled descriptors; regenerate it.")
            return 1
    else:
        target.write_text(text, encoding="utf-8", newline="")
    print(f"{len(catalog['tools'])} bridge tools, version {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
