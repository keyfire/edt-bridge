"""Internal package for native 1C form testing (thin client, Apache web client, and external web stand)."""

from __future__ import annotations

from .config import (
    CheckError,
    RunConfig,
    RunReport,
    Timeline,
    desugar_button_scenario,
)
from .diagnostics import DiagnosticReducer, answer
from .drivers import (
    ExternalWebDomDriver,
    SessionDriver,
    ThinTestManagerDriver,
    WebTestManagerDriver,
    run,
    select_driver,
)
from .provisioner import InfobaseProvisioner

__all__ = [
    "CheckError",
    "DiagnosticReducer",
    "ExternalWebDomDriver",
    "InfobaseProvisioner",
    "RunConfig",
    "RunReport",
    "SessionDriver",
    "ThinTestManagerDriver",
    "Timeline",
    "WebTestManagerDriver",
    "answer",
    "desugar_button_scenario",
    "run",
    "select_driver",
]
