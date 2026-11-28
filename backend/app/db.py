import os
import sqlite3
from pathlib import Path

数据目录 = Path(os.environ.get("数据目录", Path(__file__).resolve().parent.parent / "data"))
夹具目录 = Path(os.environ.get("夹具目录", Path(__file__).resolve().parent.parent.parent / "fixtures"))
库路径 = 数据目录 / "租约台.db"


def 连接(立即: bool = False) -> sqlite3.Connection:
    """返回连接。

    立即=True 时关闭默认隐式事务并显式 BEGIN IMMEDIATE，
    让“查重—写入”这一对在写锁内完成，避免两路标记互盖。
    """
    数据目录.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(库路径, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    if 立即:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
    return conn
