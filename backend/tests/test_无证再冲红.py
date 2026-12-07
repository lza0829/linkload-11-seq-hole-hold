# -*- coding: utf-8 -*-
"""test_无证再冲红.py —— 无证（含残证作废后）再次乱序冲写，仍须失败闭。

工单路径最后一环「无证再冲红」：
1. 砍半残证被对账作废后，账上无有效空洞证，再冲跳号序仍被同一错码钉死；
2. 连续再冲（跳序 3、4）全部红牌，且流水始终不吞乱序偏移；
3. 伪造/跨像借用证号不能给乱序冲写背书（旁路像票串不进）；
4. 新闸实例重开同一库（模拟服务拉起）后纪律不变；
5. 真多线程风暴冲同一缺口，败方错码全部钉死，且只登一张有效证。
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.modules.序空洞搁置.seq_hole_gate import (  # noqa: E402
    序空洞闸,
    注入跳号,
    载入夹具,
)

IMG = "像-seq-hole-torn"
残证号 = "洞证-torn-01"


@pytest.fixture()
def 已回空闸(tmp_path: Path) -> 序空洞闸:
    g = 序空洞闸(库径=tmp_path / "seq_hole_no_cert.db")
    载入夹具(g, "seq_hole_torn")
    g.恢复对账()  # 半证作废 → 账上无有效证
    return g


def test_残证回空后无证再冲_仍钉序空洞未搁(已回空闸: 序空洞闸) -> None:
    r1 = 已回空闸.写址(IMG, 3)
    assert r1["ok"] is False
    assert r1["错码"] == "序空洞未搁"
    assert r1["缺口序"] == 2
    assert r1["证号"], "闸检测到跳号应当场补登空洞证留痕"

    r2 = 已回空闸.写址(IMG, 4)
    assert r2["ok"] is False
    assert r2["错码"] == "序空洞未搁"
    assert r2["证号"] == r1["证号"], "同一缺口复用同一张证"

    视图 = 已回空闸.水位视图(IMG)
    assert 视图["已写序"] == [1]
    assert len(视图["有效洞"]) == 1
    assert 已回空闸.巡检()["异常"] == []


def test_新实例重开库_无证再冲纪律不变(已回空闸: 序空洞闸) -> None:
    重启闸 = 序空洞闸(库径=已回空闸.库径)
    # 重启后残证仍为废、无有效洞
    assert 重启闸.水位视图(IMG)["空洞水位"] is None
    r = 重启闸.写址(IMG, 3)
    assert r["ok"] is False and r["错码"] == "序空洞未搁"
    assert r["缺口序"] == 2
    assert 重启闸.水位视图(IMG)["已写序"] == [1]


def test_伪造证号与邻像证号均不能背书冲写(已回空闸: 序空洞闸) -> None:
    # 干净的一跳场景：像-伪 缺口 2 已登记有效证
    真跳 = 注入跳号(已回空闸, "像-伪票", 缺口序=2)
    邻跳 = 注入跳号(已回空闸, "像-邻票", 缺口序=2)

    for 伪证 in ("洞证-9999", 残证号, 邻跳["证号"]):
        r = 已回空闸.写址("像-伪票", 3, 证号=伪证, 来源="旁路像票串")
        assert r["ok"] is False, f"伪证 {伪证} 竟给冲写放行了"
        assert r["错码"] == "序空洞未搁"
        assert r["证号"] == 真跳["证号"], "只能认本像本缺口的权威证"

    巡 = 已回空闸.邻像巡检()
    assert 巡["ok"] is True and 巡["串用"] == []


def test_多线程风暴无证再冲_全部失败闭(已回空闸: 序空洞闸) -> None:
    线程数 = 8
    屏障 = threading.Barrier(线程数)
    回执: list[dict] = []
    锁 = threading.Lock()

    def 冲(i: int) -> None:
        屏障.wait()
        r = 已回空闸.写址(IMG, 3, 来源=f"风暴-{i}")
        with 锁:
            回执.append(r)

    ts = [threading.Thread(target=冲, args=(i,)) for i in range(线程数)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=15)
    assert all(not t.is_alive() for t in ts)

    assert len(回执) == 线程数
    assert all(r["ok"] is False and r["错码"] == "序空洞未搁" for r in 回执)
    视图 = 已回空闸.水位视图(IMG)
    assert 视图["已写序"] == [1]
    assert len(视图["有效洞"]) == 1  # 风暴只登一张权威洞证
    assert 已回空闸.巡检()["异常"] == []
