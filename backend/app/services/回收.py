from __future__ import annotations

import uuid

from app.db import 连接
from app.services import 租约, 校验, 说明


def _留痕(conn, 操作, 租约号="", 详情=""):
    conn.execute(
        "INSERT INTO 操作留痕(时刻,操作,租约号,详情) VALUES (?,?,?,?)",
        (校验.此刻(), 操作, 租约号, 详情),
    )


def _入匣(conn, row: dict, 原因: str) -> dict:
    """在既有事务内为逾期租约登记回收匣；已有待回收行则原样返回。

    调用方须自行提交/回滚。
    """
    租约号 = row["租约号"]
    已有 = conn.execute(
        "SELECT 回收号 FROM 回收匣 WHERE 租约号=? AND 状态='待回收'", (租约号,)
    ).fetchone()
    if 已有:
        return dict(
            conn.execute(
                "SELECT * FROM 回收匣 WHERE 回收号=?", (已有["回收号"],)
            ).fetchone()
        )
    回收号 = f"rc-{uuid.uuid4().hex[:8]}"
    conn.execute(
        """INSERT INTO 回收匣(回收号,租约号,池键,租户,原因,状态,入匣时,处置时)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            回收号,
            租约号,
            row["池键"],
            row["租户"],
            原因,
            "待回收",
            校验.此刻(),
            "",
        ),
    )
    _留痕(conn, "租约入回收匣", 租约号, 原因)
    return dict(conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone())


def 入匣(body: dict) -> dict:
    租约号 = 校验.租约号(body.get("租约号"))
    原因 = str(body.get("原因") or "到期未续")
    conn = 连接(立即=True)
    try:
        row = conn.execute("SELECT * FROM 租约 WHERE 租约号=?", (租约号,)).fetchone()
        if not row:
            raise ValueError("无此租约")
        if row["状态"] == "已回收":
            raise ValueError("已回收租约不可入匣")
        if row["状态"] != "逾期":
            租约._标逾期(conn, row, "入回收匣")
        item = _入匣(conn, dict(row), 原因)
        conn.commit()
        return item
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 确认回收(回收号: str) -> dict:
    conn = 连接(立即=True)
    try:
        row = conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone()
        if not row:
            raise ValueError("无此回收记录")
        if row["状态"] != "待回收":
            raise ValueError("仅待回收可确认")
        conn.execute(
            "UPDATE 回收匣 SET 状态='已回收', 处置时=? WHERE 回收号=?",
            (校验.此刻(), 回收号),
        )
        租约.标记回收(row["租约号"], conn)
        _留痕(conn, "确认回收", row["租约号"], 回收号)
        conn.commit()
        return dict(conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone())
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 作废(回收号: str, 原因: str = "误回收") -> dict:
    conn = 连接(立即=True)
    try:
        row = conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone()
        if not row:
            raise ValueError("无此回收记录")
        if row["状态"] != "待回收":
            raise ValueError("仅待回收可作废")
        conn.execute(
            "UPDATE 回收匣 SET 状态='已作废', 处置时=?, 原因=? WHERE 回收号=?",
            (校验.此刻(), 原因, 回收号),
        )
        _留痕(conn, "回收作废", row["租约号"], 原因)
        conn.commit()
        return dict(conn.execute("SELECT * FROM 回收匣 WHERE 回收号=?", (回收号,)).fetchone())
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def 扫描并入匣() -> list:
    return 租约.扫描逾期()
