"""edt_test_form and test-form: loading .cfe extensions into an isolated copy of the test infobase."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from edt_bridge_mcp import cli, form_run, native_form, native_web


class _FakeIbcmd:
    """Fake ibcmd process matching 1C 8.5.1 behavior for extension list/load/apply/update."""

    def __init__(self, *, initial=(), inside=None, refuse=None):
        self.extensions = list(initial)
        self.inside = dict(inside or {})
        self.refuse = dict(refuse or {})
        self.calls = []
        self._loading = None

    def spawn(self, _stack, argv, _env, log, **_kwargs):
        self.calls.append(list(argv))
        words = [word for word in argv[1:] if not word.startswith("-")]
        action = " ".join(words[:2])
        options = {
            word.split("=", 1)[0]: word.split("=", 1)[1]
            for word in argv
            if word.startswith("--") and "=" in word
        }
        text, code = "", 0
        if action in self.refuse:
            text, code = self.refuse[action], 1
        elif action == "extension list":
            text = "".join(
                f'name                         : "{name}"\nsafe-mode                    : yes\n\n'
                for name in self.extensions
            )
        elif action == "config load":
            name = options["--extension"]
            self._loading = (name, Path(words[2]).name)
            if name not in self.extensions:
                self.extensions.append(name)
            # Simulate ibcmd mutating the copy on disk.
            db_path = Path(options["--db-path"])
            (db_path / "1Cv8.1CD").write_bytes(b"with-extension")
        elif action == "config apply":
            name, filename = self._loading
            held = self.inside.get(filename, name)
            self.extensions = [held if existing == name else existing for existing in self.extensions]
        elif action == "extension update":
            target = options.get("--name", "")
            if target not in self.extensions:
                text = f"[ERROR] Extension '{target}' not found."
                code = 1
        log.write_text(text, encoding="utf-8", newline="")
        return SimpleNamespace(wait=lambda timeout=None: code, poll=lambda: code, pid=0)

    def actions(self):
        return [
            " ".join([word for word in call[1:] if not word.startswith("-")][:2])
            for call in self.calls
            if Path(call[0]).name == "ibcmd"
        ]


@pytest.fixture
def env_setup(tmp_path):
    platform = tmp_path / "platform"
    platform.mkdir()
    for program in ("1cv8", "ibcmd"):
        (platform / program).touch()
    conf = platform / "conf"
    conf.mkdir()
    (conf / "conf.cfg").write_text(
        "DisableUnsafeActionProtection=.*/edt-bridge-form-run-.*;.*/edt-bridge-web-.*\n"
        "SystemLanguage=RU\n",
        encoding="utf-8",
        newline="",
    )
    infobase = tmp_path / "source-ib"
    infobase.mkdir()
    (infobase / "1Cv8.1CD").write_bytes(b"original-source")
    epf = tmp_path / "Tool.epf"
    epf.write_bytes(b"epf")
    ext_a = tmp_path / "ExtA.cfe"
    ext_a.write_bytes(b"cfe-a")
    ext_b = tmp_path / "ExtB.cfe"
    ext_b.write_bytes(b"cfe-b")
    environ = {
        form_run.ENV_INFOBASE: str(infobase),
        form_run.ENV_PLATFORM: str(platform),
        form_run.ENV_USER: "Tester",
    }
    return SimpleNamespace(
        root=tmp_path,
        platform=platform,
        infobase=infobase,
        epf=epf,
        ext_a=ext_a,
        ext_b=ext_b,
        environ=environ,
    )


def test_schema_and_toolsets_expose_extensions():
    descriptor = form_run.DESCRIPTOR
    assert "extension" in descriptor["toolsets"]
    assert set(descriptor["toolsets"]) == {"processor", "report", "extension"}
    schema = descriptor["inputSchema"]
    assert "extensions" not in schema["required"]
    ext_prop = schema["properties"]["extensions"]
    assert ext_prop["type"] == "array"
    assert ext_prop["items"]["required"] == ["path", "name"]
    assert set(ext_prop["items"]["properties"]) == {"path", "name"}
    assert "extensions" in descriptor["description"]
    assert "navigationLink" in descriptor["description"]
    assert "extensions" in descriptor["descriptionRu"]
    assert "navigationLink" in descriptor["descriptionRu"]


def test_cli_parses_repeatable_extension_flag(env_setup):
    parser = cli.build_parser("test-form")
    args = parser.parse_args([
        "--platform-bin", str(env_setup.platform),
        "--test-infobase", str(env_setup.infobase),
        "--scope", "application",
        "--navigation-link", "e1cib/data/Catalog.Items?ref=" + "0" * 32,
        "--form", "Catalog.Items.Form.ItemForm",
        "--scenario", str(env_setup.root / "scenario.json"),
        "--extension", f"ExtA={env_setup.ext_a}",
        "--extension", f"ExtB={env_setup.ext_b}",
        "--output-dir", str(env_setup.root / "out"),
    ])
    assert args.extension == [f"ExtA={env_setup.ext_a}", f"ExtB={env_setup.ext_b}"]

    no_ext = parser.parse_args([
        "--platform-bin", str(env_setup.platform),
        "--test-infobase", str(env_setup.infobase),
        "--scope", "fixture",
        "--epf", str(env_setup.epf),
        "--form", "ExternalDataProcessor.Tool.Form.Form",
        "--button", "Run",
        "--output-dir", str(env_setup.root / "out2"),
    ])
    assert no_ext.extension == []


@pytest.mark.parametrize("bad_extensions", [
    "ExtA.cfe",
    [123],
    [{"name": "ExtA"}],
    [{"path": "EXT_A"}],
    [{"name": "", "path": "EXT_A"}],
    [{"name": "ExtA", "path": ""}],
    [{"name": "1BadName", "path": "EXT_A"}],
    [{"name": "Bad Name", "path": "EXT_A"}],
    [{"name": "ExtA", "path": "EXT_A", "extra": True}],
    [{"name": "ExtA", "path": "MISSING"}],
    [{"name": "ExtA", "path": "EPF"}],
    [{"name": "ExtA", "path": "DIR_CFE"}],
    [{"name": "ExtA", "path": "EXT_A"}, {"name": "exta", "path": "EXT_B"}],
])
def test_mcp_validation_refuses_bad_extensions_before_copy(env_setup, monkeypatch, bad_extensions):
    dir_cfe = env_setup.root / "folder.cfe"
    dir_cfe.mkdir()
    tokens = {
        "EXT_A": str(env_setup.ext_a),
        "EXT_B": str(env_setup.ext_b),
        "EPF": str(env_setup.epf),
        "MISSING": str(env_setup.root / "missing.cfe"),
        "DIR_CFE": str(dir_cfe),
    }

    def resolve(value):
        if isinstance(value, list):
            return [resolve(item) for item in value]
        if isinstance(value, dict):
            return {k: tokens.get(v, v) if isinstance(v, str) else v for k, v in value.items()}
        return value

    copies = []
    monkeypatch.setattr(form_run, "fast_copyfile", lambda *args: copies.append(args))
    report = form_run.run_tool(
        {
            "path": str(env_setup.epf),
            "form": "ExternalDataProcessor.Tool.Form.Form",
            "button": "Run",
            "extensions": resolve(bad_extensions),
        },
        runner=lambda args: pytest.fail("runner must not start for invalid extensions"),
        environ=env_setup.environ,
    )
    assert report["ok"] is False
    assert report["status"] == "invalid_input"
    assert copies == []


@pytest.mark.parametrize("bad_specs", [
    ["NoEquals"],
    ["1Bad=EXT_A"],
    ["ExtA="],
    ["ExtA=MISSING"],
    ["ExtA=EPF"],
    ["ExtA=EXT_A", "exta=EXT_B"],
])
def test_cli_validation_refuses_bad_extensions_before_running(env_setup, monkeypatch, bad_specs):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    monkeypatch.setattr(native_form, "_native_check", lambda *args: pytest.fail("check must not start"))
    tokens = {
        "EXT_A": str(env_setup.ext_a),
        "EXT_B": str(env_setup.ext_b),
        "EPF": str(env_setup.epf),
        "MISSING": str(env_setup.root / "missing.cfe"),
    }
    specs = []
    for spec in bad_specs:
        name, sep, path = spec.partition("=")
        specs.append(f"{name}={tokens.get(path, path)}" if sep else spec)
    parser = cli.build_parser("test-form")
    args = parser.parse_args([
        "--platform-bin", str(env_setup.platform),
        "--test-infobase", str(env_setup.infobase),
        "--scope", "fixture",
        "--epf", str(env_setup.epf),
        "--form", "ExternalDataProcessor.Tool.Form.Form",
        "--button", "Run",
        *[item for spec in specs for item in ("--extension", spec)],
        "--output-dir", str(env_setup.root / "bad-out"),
    ])
    report = native_form.run(args)
    assert report["ok"] is False
    assert (report["status"], report["stage"]) == ("invalid_input", "validation")


def _wire_native_mocks(monkeypatch, ibcmd, events, *, session_result=None):
    monkeypatch.setattr(native_form.sys, "platform", "linux")
    monkeypatch.setattr(native_form.shutil, "which", lambda name: name)
    monkeypatch.setattr(native_form, "_spawn", ibcmd.spawn)
    monkeypatch.setattr(native_form, "_display", lambda *args: {})

    def fake_prepare(args, external, _ibcmd, _client_exe, _stack, _env, root, _deadline, _report, **_kw):
        events.append(("prepare_manager", len(ibcmd.calls)))
        return root / "manager", external

    def fake_session(args, base, external, output, _root, _manager_base, _manager_env, _enterprise,
                     _xvfb, _deadline, _steps, _launch_external=None, **_kw):
        events.append(("run_session", base, (base / "1Cv8.1CD").read_bytes(), len(ibcmd.calls)))
        return dict(session_result or {"ok": True, "status": "scenario_completed", "reads": [],
                                       "assertions": [], "timings": {"seconds": 1.0}})

    monkeypatch.setattr(native_form, "_prepare_manager", fake_prepare)
    monkeypatch.setattr(native_form, "_run_session", fake_session)


def test_thin_client_mcp_loads_extensions_into_isolated_copy_once(env_setup, monkeypatch):
    ibcmd = _FakeIbcmd(inside={"ExtA.cfe": "ExtA", "ExtB.cfe": "ExtB"})
    events = []
    _wire_native_mocks(monkeypatch, ibcmd, events)

    copies = []
    real_copy = form_run.fast_copyfile

    def track_copy(src, dst):
        copies.append((Path(src), Path(dst)))
        return real_copy(src, dst)

    monkeypatch.setattr(form_run, "fast_copyfile", track_copy)
    monkeypatch.setattr(native_form, "fast_copyfile", track_copy)

    answer = form_run.run_tool(
        {
            "path": str(env_setup.epf),
            "form": "ExternalDataProcessor.Tool.Form.Form",
            "steps": [{"action": "read_form"}],
            "extensions": [
                {"name": "ExtA", "path": str(env_setup.ext_a)},
                {"name": "ExtB", "path": str(env_setup.ext_b)},
            ],
        },
        runner=native_form.run,
        environ=env_setup.environ,
    )

    assert answer["ok"] is True
    assert answer["loadedExtensions"] == ["ExtA", "ExtB"]
    assert len(copies) == 1
    assert ibcmd.actions() == [
        "config load", "config apply",
        "config load", "config apply",
        "extension update", "extension update",
    ]
    assert all("--user=Tester" in call for call in ibcmd.calls)
    updates = [call for call in ibcmd.calls if "update" in call]
    assert [next(w for w in call if w.startswith("--name=")) for call in updates] == [
        "--name=ExtA", "--name=ExtB"
    ]
    assert all("--safe-mode=no" in call and "--unsafe-action-protection=no" in call for call in updates)
    # Extensions finished loading BEFORE manager setup and client launch.
    assert events[0] == ("prepare_manager", len(ibcmd.calls))
    assert events[1][0] == "run_session"
    session_base, session_bytes, calls_at_session = events[1][1:]
    assert calls_at_session == len(ibcmd.calls)
    assert session_base != env_setup.infobase
    assert session_bytes == b"with-extension"
    assert (env_setup.infobase / "1Cv8.1CD").read_bytes() == b"original-source"


def test_cli_thin_client_with_extension_copies_infobase_and_leaves_source_untouched(env_setup, monkeypatch):
    ibcmd = _FakeIbcmd(inside={"ExtA.cfe": "ExtA"})
    events = []
    _wire_native_mocks(monkeypatch, ibcmd, events)

    scenario_file = env_setup.root / "scenario.json"
    scenario_file.write_text(json.dumps({"version": 1, "steps": [{"action": "read_form"}]}),
                             encoding="utf-8", newline="")
    parser = cli.build_parser("test-form")
    args = parser.parse_args([
        "--platform-bin", str(env_setup.platform),
        "--test-infobase", str(env_setup.infobase),
        "--scope", "application",
        "--navigation-link", "e1cib/data/Catalog.Items?ref=" + "0" * 32,
        "--form", "Catalog.Items.Form.ItemForm",
        "--scenario", str(scenario_file),
        "--extension", f"ExtA={env_setup.ext_a}",
        "--output-dir", str(env_setup.root / "cli-out"),
    ])

    report = native_form.run(args)

    assert report["ok"] is True
    assert report["loadedExtensions"] == ["ExtA"]
    assert "extensions" in report["timings"]["stages"]
    assert "infobaseCopy" in report["timings"]["stages"]
    assert ibcmd.actions() == ["config load", "config apply", "extension update"]
    db_paths = {w.split("=", 1)[1] for call in ibcmd.calls for w in call if w.startswith("--db-path=")}
    assert len(db_paths) == 1 and next(iter(db_paths)) != str(env_setup.infobase)
    assert events[1][1] == Path(next(iter(db_paths)))
    assert (env_setup.infobase / "1Cv8.1CD").read_bytes() == b"original-source"


def test_web_client_loads_extensions_into_web_copy_before_apache_and_fixes_worker_ownership(env_setup, monkeypatch):
    ibcmd = _FakeIbcmd(inside={"ExtA.cfe": "MyCatalogExt"})
    events = []
    _wire_native_mocks(
        monkeypatch, ibcmd, events,
        session_result={"ok": True, "status": "scenario_completed", "clientType": "web",
                        "webForm": {"title": "Item", "items": ["ExtButton | button |  | Do | 0,0 80x24"]},
                        "reads": [], "assertions": [], "timings": {"seconds": 1.0}},
    )

    chowned = []
    monkeypatch.setattr(native_web, "allow_worker_tree", lambda path: chowned.append((Path(path), len(ibcmd.calls))))

    answer = form_run.run_tool(
        {
            "webClient": True,
            "screenshot": False,
            "navigationLink": "e1cib/data/Catalog.Items?ref=" + "0" * 32,
            "form": "Catalog.Items.Form.ItemForm",
            "steps": [{"action": "read_form"}],
            "extensions": [{"name": "mycatalogext", "path": str(env_setup.ext_a)}],
        },
        runner=native_form.run,
        environ=env_setup.environ,
    )

    assert answer["ok"] is True
    assert answer["loadedExtensions"] == ["MyCatalogExt"]
    assert ibcmd.actions() == [
        "config load", "config apply", "extension update", "extension list", "extension update",
    ]
    db_paths = {Path(w.split("=", 1)[1]) for call in ibcmd.calls for w in call if w.startswith("--db-path=")}
    assert len(db_paths) == 1
    web_copy = next(iter(db_paths))
    assert web_copy != env_setup.infobase
    assert web_copy.parent.name.startswith(native_web.COPY_PREFIX)
    # Ownership refresh runs AFTER all ibcmd calls and BEFORE Apache / session starts.
    assert chowned == [(web_copy, len(ibcmd.calls))]
    assert events[0] == ("prepare_manager", len(ibcmd.calls))
    assert events[1][1] == web_copy and events[1][2] == b"with-extension"
    assert (env_setup.infobase / "1Cv8.1CD").read_bytes() == b"original-source"


def test_ibcmd_apply_failure_propagates_extension_load_failed_without_starting_client(env_setup, monkeypatch):
    ibcmd = _FakeIbcmd(refuse={"config apply": "Extension cannot be applied: Catalog.Missing not found"})
    events = []
    _wire_native_mocks(monkeypatch, ibcmd, events)

    answer = form_run.run_tool(
        {
            "webClient": True,
            "screenshot": False,
            "navigationLink": "e1cib/data/Catalog.Items?ref=" + "0" * 32,
            "form": "Catalog.Items.Form.ItemForm",
            "steps": [{"action": "read_form"}],
            "extensions": [{"name": "ExtA", "path": str(env_setup.ext_a)}],
        },
        runner=native_form.run,
        environ=env_setup.environ,
    )

    assert answer["ok"] is False
    assert answer["status"] == "extension_load_failed"
    assert answer["stage"] == "extensions"
    assert "Catalog.Missing not found" in answer["error"]
    assert "timings" in answer
    assert events == []
    assert (env_setup.infobase / "1Cv8.1CD").read_bytes() == b"original-source"


def test_extension_name_mismatch_propagates_clean_refusal_without_starting_client(env_setup, monkeypatch):
    ibcmd = _FakeIbcmd(inside={"ExtA.cfe": "ActualProjectName"})
    events = []
    _wire_native_mocks(monkeypatch, ibcmd, events)

    answer = form_run.run_tool(
        {
            "path": str(env_setup.epf),
            "form": "ExternalDataProcessor.Tool.Form.Form",
            "button": "Run",
            "extensions": [{"name": "WrongName", "path": str(env_setup.ext_a)}],
        },
        runner=native_form.run,
        environ=env_setup.environ,
    )

    assert answer["ok"] is False
    assert answer["status"] == "extension_name_mismatch"
    assert answer["stage"] == "extensions"
    assert "ActualProjectName" in answer["error"] and "WrongName" in answer["error"]
    assert events == []
    assert (env_setup.infobase / "1Cv8.1CD").read_bytes() == b"original-source"
