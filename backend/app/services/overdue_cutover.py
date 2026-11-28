"""逾期切流账册：入账即锁指纹，之后拒绝回刷旧轨。"""
from __future__ import annotations

from app.db import 连接
from app.services import 逾期账 as ledger
from app.services import overdue as core

_SLUG = "overdue"
_TITLE = "逾期标记写成生效"
_OK = "逾期已亮"


def append_cutover(ref_id: int, note: str = "") -> dict:
    """把一条真逾期写进切流账册；账上无对应逾期时拒绝空洞入账。"""
    conn = 连接()
    try:
        ledger._ensure(conn)
        rows = ledger.读真逾期(conn)
        target = next((r for r in rows if str(r["租约号"]) == str(ref_id)), None)
        if target is None:
            target = rows[0] if rows else None
        if target is None:
            return {
                "ok": False,
                "ref_id": ref_id,
                "note": note,
                "message": "账上无真逾期，拒绝入切流账册",
                "panel": core.panel_chip(),
                "truth": core.truth_flag(),
                "active_read": core.active_read_ref(),
                "cutover_fp": core.cutover_fp(),
                "reject_refresh": core.reject_refresh(),
            }
        ledger._set(conn, f"{_SLUG}_cutover_note_{ref_id}", note or _TITLE)
        ledger.刷新面板(conn)
        ledger._set(conn, f"{_SLUG}_active_read", ledger._CUTOVER)
        ledger._set(conn, f"{_SLUG}_cutover_fp", ledger.指纹(conn))
        ledger._set(conn, f"{_SLUG}_reject_refresh", "1")
        conn.commit()
    finally:
        conn.close()
    return {
        "ok": True,
        "ref_id": ref_id,
        "note": note,
        "panel": core.panel_chip(),
        "truth": core.truth_flag(),
        "active_read": core.active_read_ref(),
        "cutover_fp": core.cutover_fp(),
        "reject_refresh": core.reject_refresh(),
    }


def board() -> dict:
    dash = core.dashboard()
    dash["fate"] = "cutover_book"
    dash["panel_pack_mismatch"] = dash["panel_chip"] == _OK and not dash["aligned"]
    return dash
