"""Backwards-compatibility re-export shim for ``edt_bridge_mcp.test_runner.ci_reports``."""

from __future__ import annotations

from .test_runner.ci_reports import (
    ALLURE,
    FAILURES,
    FRAMEWORK,
    JUNIT,
    _allure_steps,
    _assertion_line,
    _assertions,
    _cases,
    _details,
    _dict,
    _message,
    _outcome,
    _phase_steps,
    _scenario_timing,
    write_form_reports,
)

__all__ = [
    "ALLURE",
    "FAILURES",
    "FRAMEWORK",
    "JUNIT",
    "write_form_reports",
]
