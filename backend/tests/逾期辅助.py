"""逾期复现夹具：用夹具键把租约摆回“已过期但仍是生效中”的现场。"""
from __future__ import annotations

import json

import pytest

from app.db import 夹具目录, 连接
from app.services import 租约, 说明


def 夹具逾期租约号() -> str:
    path = 夹具目录 / "过期租约样例.json"
    if path.is_file():
        体 = json.loads(path.read_text(encoding="utf-8"))
        if 体.get("租约号"):
            return str(体["租约号"])
    return "ls-over-04"


def 重置为逾期(租约号: str | None = None) -> str:
    """确保租约存在，并把到期时刻拨到宽限之外，状态仍为生效中。"""
    from datetime import datetime, timedelta, timezone

    租约号 = 租约号 or 夹具逾期租约号()
    if not 说明.租约一条(租约号):
        租约.申领(
            {
                "池键": "pool-db",
                "租户": "pytest-overdue",
                "租期分钟": 60,
                "立即生效": True,
                "租约号": 租约号,
            }
        )
    past = (datetime.now(timezone.utc) - timedelta(minutes=90)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    conn = 连接()
    try:
        conn.execute("DELETE FROM 回收匣 WHERE 租约号=? AND 状态='待回收'", (租约号,))
        conn.execute(
            "UPDATE 租约 SET 状态='生效中', 到期时刻=?, 更新时=? WHERE 租约号=?",
            (past, past, 租约号),
        )
        conn.commit()
    finally:
        conn.close()
    return 租约号


@pytest.fixture()
def 逾期现场(tmp_path, monkeypatch):
    """每个用例一套独立库，避免三支测共用库互相串扰。"""
    import app.db as db
    from app import seed

    data = tmp_path / "data"
    monkeypatch.setattr(db, "数据目录", data)
    monkeypatch.setattr(db, "库路径", data / "租约台.db")
    seed.初始化库()
    return data
