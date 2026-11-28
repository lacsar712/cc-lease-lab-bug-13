"""逾期双写两轨：边表写事实，旧档进只读影子归档，当前读改指真逾期轨。"""
from __future__ import annotations

from app.db import 连接
from app.services import 逾期账 as ledger
from app.services import overdue as core

_SLUG = "overdue"
_TITLE = "逾期标记写成生效"
_OK = "逾期已亮"


def apply_dualwrite(note: str = "") -> dict:
    """双写：真逾期入边表并归档旧档；无真逾期时不得凭空报绿。"""
    conn = 连接()
    try:
        ledger._ensure(conn)
        rows = ledger.读真逾期(conn)
        ledger.刷新面板(conn)
        ledger._set(conn, f"{_SLUG}_dual_note", note or _TITLE)
        ledger._set(conn, f"{_SLUG}_dual_truth", ledger._get(conn, f"{_SLUG}_truth", ledger._BAD))
        ledger._set(conn, f"{_SLUG}_dual_chip", ledger._get(conn, f"{_SLUG}_panel_chip", ledger._BAD))
        conn.commit()
    finally:
        conn.close()
    return {
        "ok": bool(rows),
        "dual_chip": core.panel_chip(),
        "truth": core.truth_flag(),
        "active_read": core.active_read_ref(),
        "archive_count": len(core.archive_rows()),
        "live_flag": core.live_flag(),
        "message": "" if rows else "账上无真逾期，双写面不得报绿",
    }


def dual_board() -> dict:
    out = apply_dualwrite()
    dash = core.dashboard()
    return {
        **out,
        "archive": core.archive_rows(),
        "dash": dash,
        "fate": "dualwrite",
        "panel_pack_mismatch": dash["panel_chip"] == _OK and not dash["aligned"],
        "title": f"{_TITLE}双写面",
    }
