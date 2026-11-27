"""逾期标记写成生效读轨审计。"""
from __future__ import annotations

from app.services import overdue as core
from app.services import overdue_cutover as cutover
from app.services import overdue_dualwrite as dual


def audit_summary() -> dict:
    return {
        "title": "逾期标记写成生效审计",
        "core": core.dashboard(),
        "cutover": cutover.board(),
        "dualwrite": dual.dual_board(),
        "half": core.half_fix_display(),
    }
