"""逾期账：双写边表与影子归档，读写分轨。

- 边表（逾期边表）记录“真逾期”事实，供扫描/互证联查；
- 影子归档（逾期归档）只追加不修改，旧轨与切流轨各留一份；
- 读引用分列：当前读指向 live_flag（真逾期），old_track 保留但不参与判定。
"""
from __future__ import annotations

import hashlib
import sqlite3

from app.db import 连接

_SLUG = "overdue"
_OK = "逾期已亮"
_BAD = "标记写反"
_OLD = "old_track"
_CUTOVER = "cutover_book"
_LIVE = "live_flag"


def _ensure(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 租约元(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )
    # 读路径高频调用：先只读探测，缺表才建，避免每次读都尝试 DDL 抢 schema 锁。
    已有 = {
        r["name"]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('逾期边表','逾期归档')"
        ).fetchall()
    }
    if "逾期边表" not in 已有:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS 逾期边表("
            "租约号 TEXT PRIMARY KEY, 池键 TEXT NOT NULL, 租户 TEXT NOT NULL, "
            "来源 TEXT NOT NULL DEFAULT '', 到期时刻 TEXT NOT NULL, 逾期时 TEXT NOT NULL)"
        )
    if "逾期归档" not in 已有:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS 逾期归档("
            "归档号 INTEGER PRIMARY KEY AUTOINCREMENT, 租约号 TEXT NOT NULL, "
            "轨道 TEXT NOT NULL, 快照 TEXT NOT NULL, 记录时 TEXT NOT NULL)"
        )


def _get(conn, key: str, default: str = "") -> str:
    _ensure(conn)
    r = conn.execute("SELECT 值 FROM 租约元 WHERE 键=?", (key,)).fetchone()
    return r["值"] if r else default


def _set(conn, key: str, value: str) -> None:
    _ensure(conn)
    conn.execute(
        "INSERT INTO 租约元(键,值) VALUES (?,?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (key, value),
    )


def 指纹(conn) -> str:
    _ensure(conn)
    rows = conn.execute(
        "SELECT 租约号,到期时刻 FROM 逾期边表 ORDER BY 租约号"
    ).fetchall()
    if not rows:
        return "stale-fp"
    raw = "|".join(f"{r['租约号']}:{r['到期时刻']}" for r in rows)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def 记逾期(conn, row, 来源: str, 时刻: str) -> None:
    """双写两轨：边表写事实，影子归档留旧档与切流档；当前读切到真逾期轨。"""
    _ensure(conn)
    conn.execute(
        "INSERT INTO 逾期边表(租约号,池键,租户,来源,到期时刻,逾期时) "
        "VALUES (?,?,?,?,?,?) ON CONFLICT(租约号) DO UPDATE SET "
        "来源=excluded.来源, 到期时刻=excluded.到期时刻, 逾期时=excluded.逾期时",
        (row["租约号"], row["池键"], row["租户"], 来源, row["到期时刻"], 时刻),
    )
    快照旧 = f"状态={row['状态']};到期={row['到期时刻']}"
    for 轨道, 快照 in ((_OLD, 快照旧), (_CUTOVER, "状态=逾期")):
        conn.execute(
            "INSERT INTO 逾期归档(租约号,轨道,快照,记录时) "
            "SELECT ?,?,?,? WHERE NOT EXISTS ("
            "SELECT 1 FROM 逾期归档 WHERE 租约号=? AND 轨道=?)",
            (row["租约号"], 轨道, 快照, 时刻, row["租约号"], 轨道),
        )
    刷新面板(conn)


def 刷新面板(conn=None) -> dict:
    """按实况刷新页灯与真值：仍有未落账的逾期，页灯不得报绿。"""
    own = conn is None
    if own:
        conn = 连接()
    try:
        _ensure(conn)
        try:
            规行 = conn.execute(
                "SELECT 值 FROM 租账规 WHERE 键='心跳宽限分钟'"
            ).fetchone()
            宽限 = int(规行["值"]) if 规行 else 15
        except (ValueError, sqlite3.Error):
            宽限 = 15
        未标记 = 逾期未标记(conn, 宽限)
        真逾期 = 读真逾期(conn)
        账实不符 = sorted(
            r["租约号"]
            for r in conn.execute(
                "SELECT 租约号 FROM 租约 WHERE 状态='逾期'"
            ).fetchall()
            if r["租约号"] not in {x["租约号"] for x in 真逾期}
        )
        归档 = conn.execute("SELECT COUNT(*) FROM 逾期归档").fetchone()[0]
        fp = 指纹(conn)
        if 未标记 or 账实不符:
            chip = 真值 = _BAD
            live = ""
        elif 真逾期:
            chip = 真值 = _OK
            live = "真逾期"
        else:
            chip = 真值 = _OK
            live = "无逾期"
        _set(conn, f"{_SLUG}_panel_chip", chip)
        _set(conn, f"{_SLUG}_truth", 真值)
        _set(conn, f"{_SLUG}_live_flag", live)
        # 读引用分列：旧轨只在首次刷新时迁移到真逾期轨；
        # 已选中的切流账册轨不得被例行刷新覆盖回去。
        if _get(conn, f"{_SLUG}_active_read", _OLD) not in (_CUTOVER, _LIVE):
            _set(conn, f"{_SLUG}_active_read", _LIVE)
        _set(conn, f"{_SLUG}_cutover_fp", fp)
        _set(conn, f"{_SLUG}_reject_refresh", "1" if (真值 == _OK and 归档) else "0")
        if not _get(conn, f"{_SLUG}_old_track", ""):
            _set(conn, f"{_SLUG}_old_track", _OLD)
        if own:
            conn.commit()
        return {
            "chip": chip,
            "truth": 真值,
            "live_flag": live,
            "active_read": _get(conn, f"{_SLUG}_active_read", _LIVE),
            "cutover_fp": fp,
            "archive_count": 归档,
            "unmarked": 未标记,
            "ledger_mismatch": 账实不符,
        }
    finally:
        if own:
            conn.close()


def 读真逾期(conn=None) -> list[dict]:
    """当前读源：边表 ∩ 租约当前状态=逾期，页面/扫描/互证共用。"""
    own = conn is None
    if own:
        conn = 连接()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT e.租约号, e.池键, e.租户, e.来源, e.到期时刻, e.逾期时, l.状态 "
            "FROM 逾期边表 e JOIN 租约 l ON l.租约号=e.租约号 "
            "WHERE l.状态='逾期' ORDER BY e.租约号"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def 读切流账册(conn=None) -> list[dict]:
    own = conn is None
    if own:
        conn = 连接()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT a.归档号, a.租约号, a.快照, a.记录时 FROM 逾期归档 a "
            "JOIN 租约 l ON l.租约号=a.租约号 "
            "WHERE a.轨道=? AND l.状态='逾期' ORDER BY a.归档号",
            (_CUTOVER,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def 读旧轨(conn=None) -> list[dict]:
    own = conn is None
    if own:
        conn = 连接()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT 归档号, 租约号, 快照, 记录时 FROM 逾期归档 "
            "WHERE 轨道=? ORDER BY 归档号",
            (_OLD,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        if own:
            conn.close()


def 有真逾期(conn=None) -> bool:
    return bool(读真逾期(conn))


def 逾期未标记(conn=None, 宽限: int = 15) -> list[str]:
    """状态仍写生效中/已续约、但按宽限已过期的租约号（真逾期未落账）。"""
    from app.services import 校验

    own = conn is None
    if own:
        conn = 连接()
    try:
        rows = conn.execute(
            "SELECT 租约号, 到期时刻 FROM 租约 WHERE 状态 IN ('生效中','已续约')"
        ).fetchall()
        return sorted(
            r["租约号"] for r in rows if 校验.是否到期(r["到期时刻"], 宽限)
        )
    finally:
        if own:
            conn.close()


def 真生效号(conn=None, 宽限: int = 15) -> set[str]:
    """仍属有效生效的租约号：状态生效/续约且未逾期，逾期账不得混入。"""
    from app.services import 校验

    own = conn is None
    if own:
        conn = 连接()
    try:
        rows = conn.execute(
            "SELECT 租约号, 到期时刻 FROM 租约 WHERE 状态 IN ('生效中','已续约')"
        ).fetchall()
        return {r["租约号"] for r in rows if not 校验.是否到期(r["到期时刻"], 宽限)}
    finally:
        if own:
            conn.close()
