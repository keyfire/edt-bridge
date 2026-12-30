"""Unit tests for native_extensions.load_extensions ibcmd call reduction and edge cases."""
from __future__ import annotations

import contextlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from edt_bridge_mcp import native_extensions


class _TestError(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


class _FakeIbcmd:
    """Matches 1C 8.5.1 ibcmd extension list/load/apply/update semantics."""

    def __init__(self, *, initial=None, inside=None, refuse=None):
        # dict[name, dict[field, value]] preserving insertion order
        self.entries: dict[str, dict[str, str]] = {}
        for item in (initial or ()):
            if isinstance(item, str):
                self.entries[item] = {
                    "safe-mode": "yes",
                    "unsafe-action-protection": "yes",
                    "security-profile-name": "",
                }
            else:
                name = item["name"]
                self.entries[name] = {k: v for k, v in item.items() if k != "name"}
        self.inside = dict(inside or {})
        self.refuse = dict(refuse or {})
        self.calls: list[list[str]] = []
        self._loading: tuple[str, str] | None = None

    def spawn(self, _stack, argv, _env, log):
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
            blocks = []
            for name, fields in self.entries.items():
                lines = [f'name                         : "{name}"']
                for key, value in fields.items():
                    lines.append(f"{key:<29}: {value}")
                blocks.append("\n".join(lines))
            text = "\n\n".join(blocks) + ("\n" if blocks else "")
        elif action == "config load":
            name = options["--extension"]
            self._loading = (name, Path(words[2]).name)
            self.entries.setdefault(name, {
                "safe-mode": "yes",
                "unsafe-action-protection": "yes",
                "security-profile-name": "",
            })
        elif action == "config apply":
            name, filename = self._loading
            held = self.inside.get(filename, name)
            state = self.entries.pop(name, {
                "safe-mode": "yes",
                "unsafe-action-protection": "yes",
                "security-profile-name": "",
            })
            self.entries[held] = state
        elif action == "extension update":
            target = options.get("--name", "")
            if target not in self.entries:
                text = f"[ERROR] Extension '{target}' not found."
                code = 1
            else:
                if "--safe-mode" in options:
                    self.entries[target]["safe-mode"] = options["--safe-mode"]
                if "--unsafe-action-protection" in options:
                    self.entries[target]["unsafe-action-protection"] = options["--unsafe-action-protection"]
        log.write_text(text, encoding="utf-8")
        return SimpleNamespace(wait=lambda timeout=None: code, poll=lambda: code)

    def actions(self) -> list[str]:
        return [
            " ".join([word for word in call[1:] if not word.startswith("-")][:2])
            for call in self.calls
        ]


def _make_infobase(tmp_path: Path, fake: _FakeIbcmd, *, failure_status=lambda _a, _b: None):
    return native_extensions.Infobase(
        contextlib.ExitStack(),
        tmp_path / "ibcmd",
        {},
        tmp_path,
        tmp_path / "db",
        None,
        30.0,
        spawn=fake.spawn,
        log_reader=lambda log: log.read_text(encoding="utf-8"),
        failure_status=failure_status,
        remaining=lambda _d: 30.0,
        error_cls=_TestError,
        timeout_message="timeout",
    )


def test_single_new_extension_uses_three_ibcmd_calls_without_listing(tmp_path):
    fake = _FakeIbcmd()
    ib = _make_infobase(tmp_path, fake)
    cfe = tmp_path / "ExtA.cfe"

    loaded = native_extensions.load_extensions(ib, [("ExtA", cfe)], error_cls=_TestError)

    assert loaded == ["ExtA"]
    assert fake.actions() == ["config load", "config apply", "extension update"]
    assert fake.entries["ExtA"]["safe-mode"] == "no"
    assert fake.entries["ExtA"]["unsafe-action-protection"] == "no"


def test_existing_extension_reload_uses_three_ibcmd_calls_and_clears_security_flags(tmp_path):
    fake = _FakeIbcmd(initial=[{
        "name": "ExtA",
        "safe-mode": "yes",
        "unsafe-action-protection": "yes",
        "security-profile-name": "",
    }])
    ib = _make_infobase(tmp_path, fake)
    cfe = tmp_path / "ExtA.cfe"

    loaded = native_extensions.load_extensions(ib, [("ExtA", cfe)], error_cls=_TestError)

    assert loaded == ["ExtA"]
    assert fake.actions() == ["config load", "config apply", "extension update"]
    assert fake.entries["ExtA"]["safe-mode"] == "no"
    assert fake.entries["ExtA"]["unsafe-action-protection"] == "no"


def test_multiple_extensions_skip_extension_list_when_names_match(tmp_path):
    fake = _FakeIbcmd()
    ib = _make_infobase(tmp_path, fake)

    loaded = native_extensions.load_extensions(
        ib,
        [("ExtA", tmp_path / "ExtA.cfe"), ("ExtB", tmp_path / "ExtB.cfe")],
        error_cls=_TestError,
    )

    assert loaded == ["ExtA", "ExtB"]
    assert fake.actions() == [
        "config load", "config apply",
        "config load", "config apply",
        "extension update", "extension update",
    ]


def test_case_difference_lazily_lists_once_for_entire_batch(tmp_path):
    fake = _FakeIbcmd(inside={"ExtA.cfe": "ExtA", "ExtB.cfe": "ExtB"})
    ib = _make_infobase(tmp_path, fake)

    loaded = native_extensions.load_extensions(
        ib,
        [("exta", tmp_path / "ExtA.cfe"), ("extb", tmp_path / "ExtB.cfe")],
        error_cls=_TestError,
    )

    assert loaded == ["ExtA", "ExtB"]
    assert fake.actions().count("extension list") == 1
    assert fake.actions() == [
        "config load", "config apply",
        "config load", "config apply",
        "extension update",  # optimistic miss on exta
        "extension list",    # single cached listing for both
        "extension update",  # canonical ExtA
        "extension update",  # canonical ExtB directly from cache
    ]


def test_name_mismatch_raises_clean_error_via_lazy_listing(tmp_path):
    fake = _FakeIbcmd(inside={"ExtA.cfe": "RealName"})
    ib = _make_infobase(tmp_path, fake)

    with pytest.raises(_TestError) as exc:
        native_extensions.load_extensions(ib, [("WrongName", tmp_path / "ExtA.cfe")], error_cls=_TestError)

    assert exc.value.status == "extension_name_mismatch"
    assert "RealName" in str(exc.value) and "WrongName" in str(exc.value)
    assert fake.actions() == ["config load", "config apply", "extension update", "extension list"]


def test_update_failure_for_existing_exact_name_re_raises_original_error(tmp_path):
    fake = _FakeIbcmd(refuse={"extension update": "Database is locked"})
    ib = _make_infobase(tmp_path, fake)

    with pytest.raises(_TestError) as exc:
        native_extensions.load_extensions(ib, [("ExtA", tmp_path / "ExtA.cfe")], error_cls=_TestError)

    assert exc.value.status == "setup_failed"
    assert "Database is locked" in str(exc.value)


def test_access_denied_on_update_fails_fast_without_listing(tmp_path):
    fake = _FakeIbcmd(refuse={"extension update": "Access denied"})
    ib = _make_infobase(
        tmp_path,
        fake,
        failure_status=lambda _a, text: "access_denied" if "access denied" in text.lower() else None,
    )

    with pytest.raises(_TestError) as exc:
        native_extensions.load_extensions(ib, [("ExtA", tmp_path / "ExtA.cfe")], error_cls=_TestError)

    assert exc.value.status == "access_denied"
    assert fake.actions() == ["config load", "config apply", "extension update"]


@pytest.mark.parametrize("yaxunit_state, expect_yaxunit_update", [
    ({"safe-mode": "no", "unsafe-action-protection": "no", "security-profile-name": ""}, False),
    ({"safe-mode": "yes", "unsafe-action-protection": "no", "security-profile-name": ""}, True),
    ({"safe-mode": "no", "unsafe-action-protection": "yes", "security-profile-name": ""}, True),
    ({"safe-mode": "no", "unsafe-action-protection": "no", "security-profile-name": '"Strict"'}, True),
    ({"safe-mode": "no"}, True),  # unsafe-action-protection omitted -> conservative update
])
def test_extra_unrestricted_skips_update_only_when_listing_confirms_unrestricted(
    tmp_path, yaxunit_state, expect_yaxunit_update,
):
    fake = _FakeIbcmd(initial=[{"name": "YAXUNIT", **yaxunit_state}])
    ib = _make_infobase(tmp_path, fake)
    present = ib.extensions()

    loaded = native_extensions.load_extensions(
        ib,
        [("tests", tmp_path / "tests.cfe")],
        error_cls=_TestError,
        extra_unrestricted=("YAXUNIT",),
        present=present,
    )

    assert loaded == ["tests"]
    updates = [call for call in fake.calls if "update" in call]
    updated_names = [next(w.split("=", 1)[1] for w in call if w.startswith("--name=")) for call in updates]
    assert updated_names == (["YAXUNIT", "tests"] if expect_yaxunit_update else ["tests"])
    expected_actions = ["extension list", "config load", "config apply"] + (
        ["extension update", "extension update"] if expect_yaxunit_update else ["extension update"]
    )
    assert fake.actions() == expected_actions
