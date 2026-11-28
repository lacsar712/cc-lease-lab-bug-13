import os
import tempfile
from pathlib import Path

os.environ["数据目录"] = tempfile.mkdtemp()
os.environ["夹具目录"] = str(Path(__file__).resolve().parents[2] / "fixtures")

from app.services import 校验, 互证, 说明, 回收

from 逾期辅助 import 逾期现场, 重置为逾期


def _活跃未逾期():
    out = []
    for r in 说明.租约列表():
        if r["状态"] in ("生效中", "已续约") and not 校验.是否到期(r["到期时刻"], 15):
            out.append(r["租约号"])
    return out


def test_乙_互证不得把逾期按生效误判未逾期(逾期现场):
    """失败测乙：互证按生效误判未逾期，再见红。

    夹具键标记超时后、尚未扫描时，互证必须把该租约认成逾期并列入差异，
    同时不得把它算进生效中数；扫描后互证仍须与逾期态同校。
    """
    lid = 重置为逾期()
    assert 说明.租约一条(lid)["状态"] in ("生效中", "已续约")

    rep = 互证.跑一次()
    assert lid in rep.get("逾期未标记", []), f"互证未把逾期租约列入差异：{rep}"
    assert rep["生效中数"] == len(_活跃未逾期()), f"逾期租约仍被算作生效中：{rep}"
    assert rep["是否全部对齐"] is False

    items = 回收.扫描并入匣()
    assert any(i.get("租约号") == lid for i in items)
    rep2 = 互证.跑一次()
    assert lid not in rep2.get("逾期未标记", []), rep2["差异摘要"]
    assert 说明.租约一条(lid)["状态"] == "逾期"
