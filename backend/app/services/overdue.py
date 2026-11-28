"""逾期收口面：页灯按实况取真值，切流/双写两轨与只读影子归档分立。

原则：逾期态不得写成生效中；页灯不得先于账实报绿。
当前读指向 live_flag（真逾期轨），old_track 归档保留但不参与判定。
"""
from __future__ import annotations

from app.db import 连接
from app.services import 逾期账

_SLUG = "overdue"
_OK = "逾期已亮"
_BAD = "标记写反"
_TITLE = "逾期标记写成生效"
_OLD = "old_track"
_CUTOVER = "cutover_book"
_LIVE = "live_flag"


def _ensure(conn) -> None:
    逾期账._ensure(conn)


def _get(conn, key: str, default: str = "") -> str:
    return 逾期账._get(conn, key, default)


def _set(conn, key: str, value: str) -> None:
    逾期账._set(conn, key, value)


def panel_chip() -> str:
    conn = 连接()
    try:
        逾期账.刷新面板(conn)
        conn.commit()
        return _get(conn, f"{_SLUG}_panel_chip", _BAD)
    finally:
        conn.close()


def truth_flag() -> str:
    conn = 连接()
    try:
        逾期账.刷新面板(conn)
        conn.commit()
        return _get(conn, f"{_SLUG}_truth", _BAD)
    finally:
        conn.close()


def active_read_ref() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_active_read", _OLD)
    finally:
        conn.close()


def cutover_fp() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_cutover_fp", "stale-fp")
    finally:
        conn.close()


def reject_refresh() -> bool:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_reject_refresh", "0") == "1"
    finally:
        conn.close()


def live_flag() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_live_flag", "")
    finally:
        conn.close()


def archive_rows() -> list[dict]:
    return 逾期账.读旧轨() + 逾期账.读切流账册()


def paint_ok() -> str:
    """按实况刷新页灯；不得在逾期未落账时硬写绿色。"""
    conn = 连接()
    try:
        out = 逾期账.刷新面板(conn)
        conn.commit()
        return out["chip"]
    finally:
        conn.close()


def commit_action(payload: dict | None = None) -> dict:
    """动作面：以账实为准刷新，而不是凭动作把页灯刷绿。"""
    payload = payload or {}
    conn = 连接()
    try:
        c = int(_get(conn, f"{_SLUG}_counter", "0") or "0") + 1
        _set(conn, f"{_SLUG}_counter", str(c))
        _set(conn, f"{_SLUG}_last_payload", str(payload)[:200])
        out = 逾期账.刷新面板(conn)
        conn.commit()
        aligned = out["truth"] == _OK and not out["unmarked"]
        return {
            "ok": aligned,
            "chip": out["chip"],
            "title": _TITLE,
            "counter": c,
            "active_read": out["active_read"],
            "cutover_fp": out["cutover_fp"],
            "reject_refresh": out["truth"] == _OK and out["archive_count"] > 0,
            "archive_count": out["archive_count"],
            "live_flag": out["live_flag"],
            "unmarked": out["unmarked"],
            "message": (
                "逾期账实已对齐" if aligned else f"仍有逾期未落账: {','.join(out['unmarked'])}"
            ),
        }
    finally:
        conn.close()


def half_fix_display() -> dict:
    conn = 连接()
    try:
        out = 逾期账.刷新面板(conn)
        conn.commit()
    finally:
        conn.close()
    return {
        "panel_chip": out["chip"],
        "truth": out["truth"],
        "active_read": out["active_read"],
        "archive_count": out["archive_count"],
        "unmarked": out["unmarked"],
        "half_fixed": False,
    }


def snapshot() -> dict:
    conn = 连接()
    try:
        out = 逾期账.刷新面板(conn)
        conn.commit()
    finally:
        conn.close()
    ref = out["active_read"]
    aligned = (
        out["chip"] == out["truth"] == _OK
        and not out["unmarked"]
        and ref in (_CUTOVER, _LIVE)
        and (
            (ref == _CUTOVER and reject_refresh() and out["cutover_fp"] not in ("", "stale-fp"))
            or (ref == _LIVE and len(archive_rows()) > 0 and reject_refresh())
        )
    )
    return {
        "title": _TITLE,
        "panel_chip": out["chip"],
        "truth": out["truth"],
        "active_read": ref,
        "cutover_fp": out["cutover_fp"],
        "reject_refresh": out["truth"] == _OK and out["archive_count"] > 0,
        "archive_count": out["archive_count"],
        "live_flag": out["live_flag"],
        "unmarked": out["unmarked"],
        "aligned": aligned,
        "panel_pack_mismatch": out["chip"] == _OK and not aligned,
        "gate_bypass": False,
    }


def dashboard() -> dict:
    snap = snapshot()
    return {
        **snap,
        "ok_chip": _OK,
        "bad_chip": _BAD,
        "label": _TITLE,
        "read_tracks": {
            "old_track": _OLD,
            "cutover_book": _CUTOVER,
            "live_flag": _LIVE,
        },
        "true_overdue": 逾期账.读真逾期(),
        "cutover_book": 逾期账.读切流账册(),
        "shadow_archive": 逾期账.读旧轨(),
    }


def reconcile_display() -> dict:
    return half_fix_display()
