"""Infobase provisioning, conf.cfg environment checks, .cfe loading, and TestManager infobase cache."""

from __future__ import annotations

import contextlib
import datetime
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import event_log, native_cache, native_extensions, native_web
from .._file_copy import fast_copyfile
from ._hooks import facade_attr
from . import launcher_epf as native_report
from .config import (
    _CONF,
    _DRIVER,
    _LANGUAGE_SETTING,
    _RUN_COPY_PREFIX,
    _START_FLAGS,
    _UNSAFE_SETTING,
    _CheckError,
    _Timeline,
    _form_key,
    _is_regular_file,
    _platform_failure_status,
)

_FACADE = "edt_bridge_mcp.native_form"


def _seconds_left(deadline):
    remaining = deadline - facade_attr(_FACADE, "time", time).monotonic()
    if remaining <= 0:
        raise _CheckError("timeout", "The native form check reached its time limit.")
    return remaining


def _stop_group(process):
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=2)
    # The group can still contain a platform subprocess after its leader has exited.
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired as error:
        raise _CheckError("cleanup_failed", "An owned native process did not exit.") from error


def _spawn(stack, argv, env, log, *, pass_fds=()):
    with log.open("wb") as output:
        process = subprocess.Popen(argv, cwd=log.parent, env=env, stdin=subprocess.DEVNULL, stdout=output,
                                   stderr=subprocess.STDOUT, start_new_session=True,
                                   pass_fds=pass_fds)
    stack.callback(_stop_group, process)
    return process


def _log(path):
    if not path.exists():
        return ""
    with path.open("rb") as stream:
        data = stream.read(16_384)
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace").strip()
    return data.decode("utf-8-sig", errors="replace").strip()


def _require_exit(process, deadline, message):
    try:
        code = process.wait(timeout=_seconds_left(deadline))
    except subprocess.TimeoutExpired as error:
        raise _CheckError("timeout", "The native form check reached its time limit.") from error
    if code != 0:
        raise _CheckError("setup_failed", f"{message} (exit code {code}).")


def _conf_files(platform):
    """The conf.cfg files the client of the check reads: the version's, the directory its ConfLocation
    names, and the installation root's.

    The platform also reads ~/.1cv8/1C/1cv8/conf/conf.cfg, but the check gives the client a HOME of
    its own, so the file of the person running it is not among them.
    """
    version = platform / "conf" / _CONF
    candidates = [version]
    if _is_regular_file(version):
        location = _read_conf(version).get("conflocation", (None, ""))[1]
        if location:
            candidates.append(Path(location) / _CONF)
    if len(platform.parents) >= 2:
        candidates.append(platform.parents[1] / "conf" / _CONF)
    return [path for path in dict.fromkeys(candidates) if _is_regular_file(path)]


def _read_conf(path):
    """key (case-folded) -> (key, value) of one conf.cfg; the first line of a key wins."""
    settings = {}
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        key, separator, value = line.partition("=")
        key = key.strip()
        if separator and key and not key.startswith("#"):
            settings.setdefault(key.casefold(), (key, value.strip()))
    return settings


def _posix_bre(pattern):
    """A POSIX basic regular expression, the syntax conf.cfg patterns use, as a Python pattern.

    In a basic expression ( ) { } | + ? are plain characters and the escaped forms are the operators.
    """
    converted, index = [], 0
    while index < len(pattern):
        char = pattern[index]
        if char == "\\" and index + 1 < len(pattern):
            following = pattern[index + 1]
            converted.append(following if following in "(){}|" else
                             "\\" + following if following.isdigit() else re.escape(following))
            index += 2
            continue
        converted.append("\\" + char if char in "(){}|+?" else char)
        index += 1
    return re.compile("".join(converted))


def _bre_literal(text):
    return re.sub(r"([\\.\[\]*^$])", r"\\\1", text)


def _client_environment(platform, base):
    """What the conf.cfg files say about the client of this check, for the report and the preflight.

    DisableUnsafeActionProtection lists patterns that are matched against the whole connection string
    of an infobase, File="<path>"; for a file infobase: the platform opened the external object for
    .*/<path>.* and showed the warning for the bare path (measured with 8.5.1.1529 on 12.11.2026).
    Where one matches, the client opens an external data processor or report without the
    unsafe action warning; where none does, it stops at that warning, which nothing in the check can
    answer. SystemLanguage sets the platform interface language, which the captions of the standard
    report form are in. Each setting is taken from the first file that has it.
    """
    files = _conf_files(platform)
    found = {}
    for path in files:
        for folded, (_key, value) in _read_conf(path).items():
            found.setdefault(folded, (value, str(path)))
    connection = f'File="{base}";'
    patterns, source = found.get(_UNSAFE_SETTING.casefold(), ("", None))
    patterns = [pattern for pattern in patterns.split(";") if pattern.strip()]
    matched, invalid = None, []
    for pattern in patterns:
        try:
            if _posix_bre(pattern).fullmatch(connection):
                matched = pattern
                break
        except re.error:
            invalid.append(pattern)
    language, language_source = found.get(_LANGUAGE_SETTING.casefold(), (None, None))
    protection = {"setting": _UNSAFE_SETTING, "patterns": patterns, "source": source,
                  "disabledForTestInfobase": matched is not None}
    if matched is not None:
        protection["matchedPattern"] = matched
    if invalid:
        protection["invalidPatterns"] = invalid
    return {"confFiles": [str(path) for path in files], "connectionString": connection,
            "unsafeActionProtection": protection,
            "systemLanguage": {"setting": _LANGUAGE_SETTING, "value": language, "source": language_source}}


def _suggested_pattern(base):
    if base.parent.name.startswith(_RUN_COPY_PREFIX):
        # edt_test_form works on a fresh copy in a directory with a random suffix.
        return f".*/{_RUN_COPY_PREFIX}.*"
    if base.parent.name.startswith(native_web.COPY_PREFIX):
        return f".*/{native_web.COPY_PREFIX}.*"
    return ".*" + _bre_literal(str(base)) + ".*"


def _require_client_environment(args, platform, base, external, report):
    environment = _client_environment(platform, base)
    report["clientEnvironment"] = environment
    protection = environment["unsafeActionProtection"]
    if protection["disabledForTestInfobase"] or not external:
        return
    if args.user:
        # The flag "Unsafe action protection" of the infobase user disables it as well; the file
        # cannot tell whether the user has it cleared.
        protection["note"] = (f"{_UNSAFE_SETTING} does not cover the test infobase; the check relies on "
                              f"the unsafe action protection flag of user {args.user} being cleared")
        return
    # The file that already holds the setting is the one the patterns are added to; patterns are
    # separated by ";".
    target = protection["source"] or platform / "conf" / _CONF
    advice = (f"Add {_suggested_pattern(base)} to {_UNSAFE_SETTING} in {target}, or sign in with --user whose "
              "unsafe action protection is cleared.")
    if protection["patterns"]:
        # The patterns are matched here by a model of the platform's rules: POSIX basic expressions over
        # the whole connection string. A pattern it misreads must not stop a run the platform would allow,
        # so the run goes on and the report says what to look at if the warning appears.
        protection["warning"] = (f"no {_UNSAFE_SETTING} pattern matches {environment['connectionString']} as the "
                                 "check reads them; if the client stops at the unsafe action warning, " + advice)
        return
    looked = [platform / "conf"] + ([platform.parents[1] / "conf"] if len(platform.parents) >= 2 else [])
    read = ", ".join(environment["confFiles"]) or f"no {_CONF} in " + " or ".join(map(str, looked))
    raise _CheckError(
        "client_environment",
        f"no {_CONF} the client reads sets {_UNSAFE_SETTING}, so the client would stop at the unsafe action "
        f"warning when it opens the external object in {environment['connectionString']}. {advice} "
        f"Read: {read}.")


def _setup_logs(root):
    """What the platform wrote while one attempt prepared the manager infobase: the designer's own
    log (/Out), the output of the designer process and the log of ibcmd."""
    logs = {}
    for key, name in (("designerLog", "designer.log"), ("designerProcessLog", "designer-process.log"),
                      ("setupLog", "ibcmd.log")):
        detail = _log(root / name)
        if detail:
            logs[key] = detail
    return logs


def _require_setup_exit(process, deadline, message, root):
    """_require_exit for a step of the manager setup: a refusal carries what the platform wrote about
    the cause, not only the exit code. A designer that fails early leaves /Out empty and says why in
    its own output."""
    try:
        _require_exit(process, deadline, message)
    except _CheckError as error:
        if error.status != "setup_failed":
            raise
        logs = _setup_logs(root)
        detail = "; ".join(f"{key}: {' '.join(logs[key].split())[:800]}" for key in
                           ("designerLog", "designerProcessLog", "setupLog") if key in logs)
        raise _CheckError("setup_failed", f"{error} {detail or 'The platform wrote nothing about the cause.'}") from None


def _format_version(driver):
    """The format version of the exported manager configuration, which the report launcher is written in."""
    try:
        return ET.parse(driver / "Configuration.xml").getroot().attrib.get("version")
    except (OSError, ET.ParseError):
        return None


def _prepare_manager(args, external, ibcmd, client_exe, stack, manager_env, root, deadline, report, *,
                     refresh=None):
    """Create the manager infobase in root, load the test driver into it and, for a report, build its
    launcher. Returns the manager infobase and the external object the client opens.

    The manager infobase is the same for every run of a platform build, so it comes from the cache when
    the cache has it (native_cache); the target metadata and the report launcher belong to the target.
    `refresh` names why a cached infobase must not be used: it is built again and replaces the entry."""
    timeline = _timeline(args)
    timeline.enter("managerInfobase")
    report["stage"] = "manager_setup"
    manager_base = root / "manager-infobase"
    designer_log = root / "designer.log"
    process_log = root / "designer-process.log"
    cache_mod = facade_attr(_FACADE, "native_cache", native_cache)
    driver_path = facade_attr(_FACADE, "_DRIVER", _DRIVER)
    cache, why = cache_mod.entry(client_exe, driver_path)
    manifest = None
    if cache is None:
        cache_report = {"status": "off", "reason": why}
    else:
        cache_report = {"key": cache.path.name, "path": str(cache.path)}
        if refresh is None:
            try:
                manifest, why = cache.take(manager_base)
            except OSError as error:
                manifest, why = None, f"unreadable: {error}"
    report["managerCache"] = cache_report
    if manifest is not None:
        cache_report["status"] = "hit"
    else:
        if cache is not None:
            # Until the new infobase is stored: a setup that fails before then still says why it built one.
            cache_report.update(status="miss", reason=refresh or why)
        create = facade_attr(_FACADE, "_spawn", _spawn)(stack, [str(ibcmd), "infobase", "--data=" + str(root / "ibcmd-data"),
                                "--db-path=" + str(manager_base), "create"],
                        manager_env, root / "ibcmd.log")
        _require_setup_exit(create, deadline, "Could not create the manager infobase", root)
        if not (manager_base / "1Cv8.1CD").is_file():
            raise _CheckError("setup_failed", "The platform did not create the manager infobase.")

    designer = [str(client_exe), "DESIGNER", "/F" + str(manager_base), *_START_FLAGS]
    standard_report_form = False
    print_form_spec = getattr(args, "_print_form", None)
    print_form_specs = getattr(args, "_print_forms", None)
    is_print_form = print_form_spec is not None or print_form_specs is not None
    assigned_cmd_spec = getattr(args, "_assigned_command", None)
    assigned_cmd_specs = getattr(args, "_assigned_commands", None)
    is_assigned_command = assigned_cmd_spec is not None or assigned_cmd_specs is not None
    form_parameters = getattr(args, "_form_parameters", None)
    launcher_form_name = ""
    if external:
        timeline.enter("targetMetadata")
        report["stage"] = "target_metadata"
        metadata = _export_target(stack, ibcmd, designer, root, manager_base, external, manager_env, deadline, report)
        ext_kind = "ExternalReport" if args.erf else "ExternalDataProcessor"
        try:
            properties = ET.parse(metadata).find("./{*}" + ext_kind + "/{*}Properties")
            default = properties.findtext("{*}DefaultForm", "").strip() if properties is not None else ""
            obj_name = properties.findtext("{*}Name", "").strip() if properties is not None else ""
        except PermissionError:
            raise
        except (OSError, ET.ParseError) as error:
            raise _CheckError("metadata_unavailable", "The platform did not export readable external object metadata.") from error
        if is_print_form:
            if properties is None:
                raise _CheckError("metadata_unavailable", "The platform did not export readable external data processor metadata.")
        elif is_assigned_command:
            if properties is None:
                raise _CheckError("metadata_unavailable", "The platform did not export readable external object metadata.")
            if default and _form_key(default) is not None and _form_key(default)[2]:
                launcher_form_name = default.rsplit(".", 1)[1]
            if not args.form:
                if default:
                    args.form = default
                    report["form"] = default
                elif obj_name:
                    args.form = f"{ext_kind}.{obj_name}.Form"
                    report["form"] = args.form
        else:
            if not args.form:
                if default:
                    args.form = default
                    report["form"] = default
                elif ext_kind == "ExternalReport" and properties is not None and obj_name and properties.findtext("{*}MainDataCompositionSchema", "").strip():
                    args.form = f"ExternalReport.{obj_name}.Form"
                    report["form"] = args.form
                else:
                    report["defaultForm"] = default
                    raise _CheckError(
                        "form_not_default",
                        "This external object declares no DefaultForm; pass form, printForm, or assignedCommand.",
                    )
            form_key = _form_key(args.form)
            kind, object_name, form_name = form_key
            if form_name is None and properties is not None and not default:
                standard_report_form = (
                    properties.findtext("{*}Name", "").casefold() == object_name
                    and bool(properties.findtext("{*}MainDataCompositionSchema", "").strip())
                )
            explicit_main_form = form_name is not None and _form_key(default) == form_key
            if not (standard_report_form or explicit_main_form):
                report["defaultForm"] = default
                raise _CheckError("form_not_default", "Select the main managed form declared by this external object.")
            if form_name is not None:
                launcher_form_name = args.form.rsplit(".", 1)[1]

    if manifest is None:
        format_version = _build_manager(stack, designer, root, manager_env, deadline, timeline, report)
        if cache is not None:
            _store_manager(cache, manager_base, format_version, cache_report, refresh or why)
    else:
        format_version = manifest["formatVersion"]

    launch_external = external
    scenario = getattr(args, "_scenario", None)
    named = isinstance(scenario, dict) and "scenarios" in scenario
    if (is_print_form or is_assigned_command or bool(form_parameters)
            or (args.erf and not getattr(args, "_web_filter", None)) or (external and named)):
        # A print form, assigned command, parameterized form or report is opened by the launcher;
        # a regular data processor also uses it when named scenarios need the form reopened between them.
        timeline.enter("reportLauncher")
        report["stage"] = "report_launcher_setup"
        launcher = root / "report-loader"
        launcher.mkdir()
        if not format_version:
            raise _CheckError("setup_failed", "The exported manager configuration names no format version.")
        kind = "ExternalReport" if args.erf else "ExternalDataProcessor"
        web_paths = getattr(args, "_web_paths", None)
        launcher_target = external
        request_dir = None
        if web_paths is not None:
            # Apache's www-data worker runs OnCreateAtServer of the launcher and cannot read files inside
            # a root-owned 0700 directory: stage the target and request file inside the web temp root.
            request_dir, launcher_target = native_web.stage_launcher_files(web_paths[0], external)
        launcher_xml = native_report.write_launcher(
            launcher, launcher_target,
            "" if (standard_report_form or is_print_form) else launcher_form_name,
            format_version,
            kind=kind, request_dir=request_dir,
            print_form=print_form_spec if not print_form_specs else None,
            print_forms=print_form_specs,
            form_parameters=form_parameters,
            assigned_command=assigned_cmd_spec if not assigned_cmd_specs else None,
            assigned_commands=assigned_cmd_specs)
        if web_paths is not None:
            native_web.allow_worker_read(request_dir / "report-request.json")
        args._launcher_form = native_report.launcher_form(
            native_report.REPORT_LAUNCHER if args.erf else native_report.FORM_LAUNCHER)
        launch_external = root / "report-loader.epf"
        build = facade_attr(_FACADE, "_spawn", _spawn)(stack, [*designer, "/LoadExternalDataProcessorOrReportFromFiles",
                              str(launcher_xml), str(launch_external), "/Out", str(designer_log)],
                       manager_env, process_log)
        _require_setup_exit(build, deadline, "Could not build the report launcher", root)
        if not _is_regular_file(launch_external):
            raise _CheckError("setup_failed", "Designer did not build the report launcher.")
    return manager_base, launch_external


def _export_target(stack, ibcmd, designer, root, manager_base, external, manager_env, deadline, report):
    """Export the metadata of the external object; returns the main XML file.

    ibcmd exports an .epf or .erf the same way the designer does (<path>.xml next to a directory) in
    about a second, the designer takes about ten: 0.9 s against 11.1 s with 8.5.1.1529 on 13.11.2026.
    The designer stays the way when ibcmd does not manage."""
    exported = root / "target-ibcmd"
    export = facade_attr(_FACADE, "_spawn", _spawn)(stack, [str(ibcmd), "config", "export", "--data=" + str(root / "ibcmd-data"),
                            "--db-path=" + str(manager_base), "--file=" + str(external), str(exported)],
                    manager_env, root / "ibcmd.log")
    try:
        _require_exit(export, deadline, "ibcmd could not export the external object")
        if not exported.with_suffix(".xml").is_file():
            raise _CheckError("setup_failed", "ibcmd exported no metadata file")
    except _CheckError as error:
        if error.status != "setup_failed":
            raise
        detail = " ".join(_log(root / "ibcmd.log").split())[:800]
        ibcmd_error = f"{error} {detail}".strip()
    else:
        report["targetMetadata"] = {"source": "ibcmd"}
        return exported.with_suffix(".xml")
    metadata = root / "target.xml"
    export = facade_attr(_FACADE, "_spawn", _spawn)(stack, [*designer, "/DumpExternalDataProcessorOrReportToFiles",
                            str(metadata), str(external), "/Out", str(root / "designer.log")],
                    manager_env, root / "designer-process.log")
    report["targetMetadata"] = {"source": "designer", "ibcmdError": ibcmd_error}
    _require_setup_exit(export, deadline, "Could not read the selected external object metadata", root)
    return metadata


def _build_manager(stack, designer, root, manager_env, deadline, timeline, report):
    """Load the test driver into the new manager infobase; returns the format version of its configuration."""
    timeline.enter("managerInfobase")
    report["stage"] = "manager_setup"
    designer_log = root / "designer.log"
    process_log = root / "designer-process.log"
    driver = root / "driver"
    driver.mkdir()
    dump = facade_attr(_FACADE, "_spawn", _spawn)(stack, [*designer, "/DumpConfigToFiles", str(driver), "-Format", "Hierarchical",
                          "/Out", str(designer_log)], manager_env, process_log)
    _require_setup_exit(dump, deadline, "Could not export the empty manager configuration", root)
    if not (driver / "Configuration.xml").is_file():
        raise _CheckError("setup_failed", "Designer did not export the manager configuration.")
    module = driver / "Ext/ManagedApplicationModule.bsl"
    module.parent.mkdir(exist_ok=True)
    shutil.copyfile(facade_attr(_FACADE, "_DRIVER", _DRIVER), module)
    for command in (["/LoadConfigFromFiles", str(driver)], ["/UpdateDBCfg"]):
        load = facade_attr(_FACADE, "_spawn", _spawn)(stack, [*designer, *command, "/Out", str(designer_log)], manager_env, process_log)
        _require_setup_exit(load, deadline, "Could not prepare the temporary manager configuration", root)
    return _format_version(driver)


def _store_manager(cache, manager_base, format_version, cache_report, why):
    """Keep the prepared manager infobase for the next checks. A cache that cannot be written costs the
    next check a setup, not this one its result. `why` is why the entry was not used: missing on the
    first check of a build, otherwise what was wrong with it."""
    rebuilt = bool(why) and why != "missing"
    try:
        if not format_version:
            raise OSError("the exported manager configuration names no format version")
        if rebuilt:
            cache.discard()
        cache.put(manager_base, format_version)
    except OSError as error:
        cache_report.update(status="storeFailed", error=str(error))
        return
    if rebuilt:
        cache_report.update(status="rebuilt", reason=why)
    else:
        cache_report.pop("reason", None)
        cache_report["status"] = "stored"


def _timeline(args):
    """The timeline of the run: run() starts it, a check called on its own gets one of its own."""
    timeline = getattr(args, "_timeline", None)
    if timeline is None:
        timeline = args._timeline = _Timeline()
    return timeline


def _read_event_log(base, started):
    """Errors the platform logged in the test infobase while the check ran, with module and line."""
    folder = base / "1Cv8Log"
    if not folder.is_dir():
        return {"read": True, "errors": []}
    if not (folder / "1Cv8.lgf").is_file() and (folder / "1Cv8.lgd").is_file():
        return {"read": False, "errors": [], "error": "the event log is in the SQLite format (1Cv8.lgd), which the check does not read"}
    try:
        # The log stamps whole seconds, so the second the check started in belongs to it.
        errors = event_log.read(folder, since=started - datetime.timedelta(seconds=1))
    except (event_log.EventLogError, OSError, ValueError) as error:
        return {"read": False, "errors": [], "error": str(error)}
    return {"read": True, "errors": errors}


class InfobaseProvisioner:
    """Prepares disposable infobase copies, loads .cfe extensions, and provisions the manager infobase."""

    def prepare_infobase(self, stack, args, platform, base, external, root, deadline, report, timeline, *,
                         web_client: bool, extensions, in_place: bool) -> tuple[Path, bool, datetime.datetime]:
        """Prepare the target infobase (copy or in-place), validate conf.cfg, and load .cfe extensions."""
        needs_copy = (
            not web_client
            and bool(extensions)
            and not getattr(args, "_infobase_is_copy", False)
            and not in_place
        )
        require_env = facade_attr(_FACADE, "_require_client_environment", _require_client_environment)
        if not web_client and not needs_copy:
            require_env(args, platform, base, external, report)

        owns_copy = False
        started = datetime.datetime.now()
        if web_client:
            report["stage"] = "web_publication"
            started = datetime.datetime.now()
            if in_place:
                args._web_paths = native_web.use_infobase_in_place(stack, base)
                base = args._web_paths[1]
            else:
                timeline.enter("infobaseCopy")
                args._web_paths = native_web.copy_infobase(stack, base)
                base = args._web_paths[1]
                owns_copy = True
            report["stage"] = "client_environment"
            require_env(args, platform, base, external, report)
            args._web_language = report["clientEnvironment"]["systemLanguage"]["value"] or "en"
        elif needs_copy:
            timeline.enter("infobaseCopy")
            started = datetime.datetime.now()
            copy_root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=_RUN_COPY_PREFIX)))
            copy = copy_root / "infobase"
            copy.mkdir()
            copy_fn = facade_attr(_FACADE, "fast_copyfile", fast_copyfile)
            copy_fn(base / "1Cv8.1CD", copy / "1Cv8.1CD")
            base = copy
            owns_copy = True
            report["stage"] = "client_environment"
            require_env(args, platform, base, external, report)
        if extensions:
            report["stage"] = "extensions"
            timeline.enter("extensions")
            ext_root = root / "extensions"
            ext_root.mkdir()
            ext_home = ext_root / "home"
            ext_home.mkdir()
            spawn_fn = facade_attr(_FACADE, "_spawn", _spawn)
            ext_mod = facade_attr(_FACADE, "native_extensions", native_extensions)
            infobase = ext_mod.Infobase(
                stack, platform / "ibcmd", dict(os.environ, HOME=str(ext_home)), ext_root, base, args.user, deadline,
                spawn=spawn_fn, log_reader=_log, failure_status=_platform_failure_status,
                remaining=_seconds_left, error_cls=_CheckError,
                timeout_message="The native form check reached its time limit.",
            )
            report["loadedExtensions"] = ext_mod.load_extensions(
                infobase, extensions, error_cls=_CheckError)
            if web_client:
                native_web.allow_worker_tree(base)
        return base, owns_copy, started

    def prepare_manager(self, args, external, ibcmd, client_exe, stack, manager_env, root, deadline, report, *,
                        refresh=None):
        prep_fn = facade_attr(_FACADE, "_prepare_manager", _prepare_manager)
        return prep_fn(args, external, ibcmd, client_exe, stack, manager_env, root, deadline, report, refresh=refresh)

    @staticmethod
    def read_event_log(base: Path, started: datetime.datetime) -> dict:
        read_fn = facade_attr(_FACADE, "_read_event_log", _read_event_log)
        return read_fn(base, started)
