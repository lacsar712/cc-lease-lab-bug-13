import os
import tempfile
from pathlib import Path

os.environ["数据目录"] = tempfile.mkdtemp()
os.environ["夹具目录"] = str(Path(__file__).resolve().parents[2] / "fixtures")

from app.services import 回收, 说明, 租约

from 逾期辅助 import 逾期现场, 重置为逾期


def test_甲_扫描逾期不得把逾期正式行写成生效中(逾期现场):
    """失败测甲：逾期正式行仍被标成生效中，先见红。

    夹具键标记超时后，回收扫描必须能命中该租约；租约状态列应落「逾期」，
    列表、详情与回收匣展示同校，不得只是换个标签而状态列仍写生效中。
    """
    lid = 重置为逾期()
    assert 说明.租约一条(lid)["状态"] in ("生效中", "已续约")

    items = 回收.扫描并入匣()
    assert any(i.get("租约号") == lid for i in items), "回收扫描找不到逾期租约"

    row = 说明.租约一条(lid)
    assert row["状态"] != "生效中", f"逾期正式行被写成 {row['状态']}"
    assert row["状态"] == "逾期", f"逾期态应落为「逾期」，实际 {row['状态']}"

    assert any(r["租约号"] == lid for r in 说明.租约列表("逾期")), "逾期列表筛不到"

    rec = [
        r for r in 说明.回收列表()
        if r["租约号"] == lid and r["状态"] == "待回收"
    ]
    assert rec, "回收匣未入匣"
    assert rec[0].get("租约状态") == "逾期", (
        f"回收匣展示的租约状态仍为 {rec[0].get('租约状态')!r}"
    )
