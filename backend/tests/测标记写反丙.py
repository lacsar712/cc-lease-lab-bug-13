import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ["数据目录"] = tempfile.mkdtemp()
os.environ["夹具目录"] = str(Path(__file__).resolve().parents[2] / "fixtures")

import pytest

from app.services import 回收, 续约, 说明, 租约

from 逾期辅助 import 逾期现场, 重置为逾期


def _待回收行(租约号):
    return [
        r for r in 说明.回收列表()
        if r["租约号"] == 租约号 and r["状态"] == "待回收"
    ]


def test_丙_双路并发标记不得互盖且拒绝写反(逾期现场):
    """争用失败测：双标记互盖，这支也红。

    两路（定时扫描 + 页面入匣）同时标记同一批逾期租约：
    - 每条租约只允许一条待回收记录，不得互盖出重复或丢失；
    - 终态必须是「逾期」，任何一路都不得回写成生效中；
    - 逾期租约不得再被心跳改写回已续约，未到期租约不得被误标逾期。
    """
    a = 重置为逾期("ls-over-04")
    b = 重置为逾期("ls-old-99")

    def 扫描():
        return 回收.扫描并入匣()

    def 手入(lid):
        return 回收.入匣({"租约号": lid, "原因": "并发入匣"})

    jobs = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for _ in range(4):
            jobs.append(pool.submit(扫描))
            jobs.append(pool.submit(手入, a))
            jobs.append(pool.submit(手入, b))
        for f in jobs:
            f.result()

    for lid in (a, b):
        rows = _待回收行(lid)
        assert len(rows) == 1, f"{lid} 待回收记录数 {len(rows)}，双标记互盖"
        assert 说明.租约一条(lid)["状态"] == "逾期", (
            f"{lid} 终态被写成 {说明.租约一条(lid)['状态']}"
        )

    with pytest.raises(ValueError):
        续约.发心跳({"租约号": a, "延长分钟": 30})
    assert 说明.租约一条(a)["状态"] == "逾期"

    with pytest.raises(ValueError):
        租约.标记逾期("ls-active-01")
    assert 说明.租约一条("ls-active-01")["状态"] == "生效中"
