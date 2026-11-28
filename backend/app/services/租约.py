from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from app.db import 连接
from app.services import 逾期账, 资源, 校验, 说明


def _默认租期分钟() -> int:
    规 = 说明.租账规()
    try:
        return max(5, int(规.get("默认租期分钟", "120")))
    except ValueError:
        return 120


def _宽限分钟() -> int:
    规 = 说明.租账规()
    try:
        return int(规.get("心跳宽限分钟", "15"))
    except ValueError:
        return 15


def _留痕(conn, 操作, 租约号="", 池键="", 详情=""):
    conn.execute(
        "INSERT INTO 操作留痕(时刻,操作,租约号,池键,详情) VALUES (?,?,?,?,?)",
        (校验.此刻(), 操作, 租约号, 池键, 详情),
    )


def 申领(body: dict) -> dict:
    池键 = 校验.池键(body.get("池键"))
    租户 = 校验.租户(body.get("租户"))
    租约号 = str(body.get("租约号") or f"ls-{uuid.uuid4().hex[:10]}")
    租约号 = 校验.租约号(租约号)
    分钟 = int(body.get("租期分钟") or _默认租期分钟())
    分钟 = 校验.正整数("租期分钟", 分钟, 下限=5, 上限=60 * 24 * 30)

    conn = 连接(立即=True)
    try:
        if conn.execute("SELECT 1 FROM 租约 WHERE 租约号=?", (租约号,)).fetchone():
            raise ValueError("租约号已存在")
        资源.预占一格(池键, conn)
        现在 = datetime.now(timezone.utc)
        到期 = 现在 + timedelta(minutes=分钟)
        iso = lambda dt: dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        生效 = bool(body.get("立即生效", True))
        状态 = "生效中" if 生效 else "待生效"
        conn.execute(
            """INSERT INTO 租约(租约号,池键,租户,状态,申领时,生效时,到期时刻,续约次数,更新时)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                租约号,
                池键,
                租户,
                状态,
                iso(现在),
                iso(现在) if 生效 else "",
                iso(到期),
                0,
                iso(现在),
            ),
        )
        _留痕(conn, "申领租约", 租约号, 池键, 租户)
        conn.commit()
        return 说明.租约一条(租约号)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 激活(租约号: str) -> dict:
    租约号 = 校验.租约号(租约号)
    conn = 连接(立即=True)
    try:
        row = conn.execute("SELECT * FROM 租约 WHERE 租约号=?", (租约号,)).fetchone()
        if not row:
            raise ValueError("无此租约")
        if row["状态"] != "待生效":
            raise ValueError("仅待生效租约可激活")
        现在 = 校验.此刻()
        conn.execute(
            "UPDATE 租约 SET 状态='生效中', 生效时=?, 更新时=? WHERE 租约号=?",
            (现在, 现在, 租约号),
        )
        _留痕(conn, "激活租约", 租约号, row["池键"])
        conn.commit()
        return 说明.租约一条(租约号)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _标逾期(conn, row, 来源: str) -> None:
    """把真逾期写进状态列与逾期账；拒绝任何回写生效中的路径。"""
    状态 = row["状态"]
    if 状态 == "已回收":
        raise ValueError("已回收租约不可标逾期")
    if 状态 == "待生效":
        raise ValueError("待生效租约不可标逾期")
    现在 = 校验.此刻()
    if 状态 != "逾期":
        if not 校验.是否到期(row["到期时刻"], 0):
            raise ValueError("租约未到期，不可标为逾期")
        conn.execute(
            "UPDATE 租约 SET 状态='逾期', 更新时=? WHERE 租约号=?",
            (现在, row["租约号"]),
        )
        _留痕(conn, "标逾期", row["租约号"], row["池键"], 来源)
    新行 = dict(row)
    新行["状态"] = "逾期"
    逾期账.记逾期(conn, 新行, 来源, 现在)


def 标记逾期(租约号: str) -> dict:
    """单条入逾期账，供回收匣/页面另一路标记共用。"""
    租约号 = 校验.租约号(租约号)
    conn = 连接(立即=True)
    try:
        row = conn.execute("SELECT * FROM 租约 WHERE 租约号=?", (租约号,)).fetchone()
        if not row:
            raise ValueError("无此租约")
        _标逾期(conn, row, "手动标记")
        conn.commit()
        return 说明.租约一条(租约号)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 标记回收(租约号: str, conn=None) -> dict:
    租约号 = 校验.租约号(租约号)
    自己 = conn is None
    if 自己:
        conn = 连接(立即=True)
    try:
        row = conn.execute("SELECT * FROM 租约 WHERE 租约号=?", (租约号,)).fetchone()
        if not row:
            raise ValueError("无此租约")
        if row["状态"] == "已回收":
            if 自己:
                conn.commit()
            return dict(row)
        池键 = row["池键"]
        conn.execute(
            "UPDATE 租约 SET 状态='已回收', 更新时=? WHERE 租约号=?",
            (校验.此刻(), 租约号),
        )
        资源.释放一格(池键, conn)
        _留痕(conn, "租约已回收", 租约号, 池键)
        if 自己:
            conn.commit()
            return 说明.租约一条(租约号)
        return dict(conn.execute("SELECT * FROM 租约 WHERE 租约号=?", (租约号,)).fetchone())
    except Exception:
        if 自己:
            conn.rollback()
        raise
    finally:
        if 自己:
            conn.close()


def 扫描逾期() -> list:
    """将已过宽限的生效租约送入回收匣，并把状态落为逾期，返回入匣列表。

    整个“查重—标记—入匣”在 BEGIN IMMEDIATE 写锁内完成，
    两路同时扫描不会互盖出重复回收记录。
    """
    宽限 = _宽限分钟()
    conn = 连接(立即=True)
    out = []
    try:
        rows = conn.execute(
            "SELECT * FROM 租约 WHERE 状态 IN ('生效中','已续约')"
        ).fetchall()
        from app.services import 回收

        for row in rows:
            if not 校验.是否到期(row["到期时刻"], 宽限):
                continue
            _标逾期(conn, row, "扫描逾期")
            item = 回收._入匣(conn, dict(row) | {"状态": "逾期"}, "到期未续")
            out.append(item)
        conn.commit()
        return out
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
