# -*- coding: utf-8 -*-
"""test_空洞搁置红.py —— 红线：序空洞出现必须搁置，乱序冲写失败闭。

钉死的验收点（对应工单「路径空洞搁置」）：
1. 重定位笺序号 1→3（缺口序 2）时，跳号写址被拒，错码钉死 ``序空洞未搁``；
2. 空洞证三要素齐全：像号、缺口序、证号；
3. 缺口之后的一切写址（4、5…）继续搁置；流水里只有正序前缀，乱序偏移不落；
4. 前缀空洞（首写即跳）同样按同一机制、同一错码搁住，缺口序=1；
5. seed 缺口序可注入（参数化 2/3/5）；
6. 真实双线程 Barrier 对撞冲写，所有冲写方都失败闭，错码无一漂移；
7. 绕过闸直接塞乱序行的旧病灶能被巡检判为「无证却乱序写成」。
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
    错码_序空洞未搁,
    序空洞闸,
    注入跳号,
    载入夹具,
)


@pytest.fixture()
def 闸(tmp_path: Path) -> 序空洞闸:
    return 序空洞闸(库径=tmp_path / "seq_hole_red.db")


def test_跳号1到3_缺口2_冲写搁置且错码钉死(闸: 序空洞闸) -> None:
    r = 注入跳号(闸, "像-红主", 缺口序=2)

    assert r["ok"] is False
    assert r["错码"] == "序空洞未搁" == 错码_序空洞未搁
    assert r["搁置"] is True
    assert r["缺口序"] == 2
    assert r["水位"] == 2
    assert r["证号"], "空洞证必须发证号"

    证 = 闸.读空洞证(r["证号"])
    assert 证 is not None
    assert 证["证号"] == r["证号"]
    assert 证["像号"] == "像-红主"            # 空洞证含像号
    assert 证["缺口序"] == 2                 # 空洞证含缺口序
    assert 证["态"] == "洞" and 证["有效"] is True

    视图 = 闸.水位视图("像-红主")
    assert 视图["闸态"] == "搁"
    assert 视图["空洞水位"] == 2
    assert 视图["序水位"] == 2


def test_缺口后后续写址一律搁置_乱序偏移不落流水(闸: 序空洞闸) -> None:
    r = 注入跳号(闸, "像-红续", 缺口序=2)
    assert r["错码"] == "序空洞未搁"

    for 序 in (4, 5, 6):
        后冲 = 闸.写址("像-红续", 序, 偏移=f"0x{序 * 8:02x}")
        assert 后冲["ok"] is False
        assert 后冲["错码"] == "序空洞未搁"
        assert 后冲["证号"] == r["证号"], "同一缺口复用同一张空洞证，不得乱发"

    视图 = 闸.水位视图("像-红续")
    assert 视图["已写序"] == [1], "只有种子正序 1 落账，3/4/5/6 全部不得进流水"
    assert 闸.巡检()["异常"] == []


def test_前缀空洞_首写即跳_缺口序为1同样搁住(闸: 序空洞闸) -> None:
    r = 闸.写址("像-前缀", 3)  # 该像第一张笺就是序 3，前面 1、2 全缺

    assert r["ok"] is False
    assert r["错码"] == "序空洞未搁"
    assert r["缺口序"] == 1, "前缀空洞的缺口锚必须钉在 1"
    证 = 闸.读空洞证(r["证号"])
    assert 证["像号"] == "像-前缀"
    assert 证["缺口序"] == 1
    assert 证["跳至序"] == 3
    assert 闸.水位视图("像-前缀")["序水位"] == 1


@pytest.mark.parametrize("缺口序,跳至", [(2, 3), (3, 4), (5, 7)])
def test_seed缺口序可注入(闸: 序空洞闸, 缺口序: int, 跳至: int) -> None:
    像 = f"像-注入-{缺口序}"
    r = 注入跳号(闸, 像, 缺口序=缺口序, 跳至序=跳至)

    assert r["ok"] is False
    assert r["错码"] == "序空洞未搁"
    assert r["缺口序"] == 缺口序
    assert 闸.水位视图(像)["已写序"] == list(range(1, 缺口序))


def test_夹具seq_hole_torn_跳号现场先被搁(闸: 序空洞闸) -> None:
    报告 = 载入夹具(闸, "seq_hole_torn")
    assert 报告["夹具"] == "seq_hole_torn"
    跳步 = [s for s in 报告["步骤"] if "跳号" in s["动作"]]
    assert 跳步 and 跳步[0]["错码"] == "序空洞未搁"
    assert 报告["水位"]["已写序"] == [1]


def test_真双线程冲写对撞_所有败方错码钉死(闸: 序空洞闸) -> None:
    """真双线程 + Barrier 同点冲同一跳号序；进程内锁 + IMMEDIATE 失败闭。"""
    注入跳号(闸, "像-对撞红", 缺口序=2)  # 先造缺口 2
    屏障 = threading.Barrier(2)
    结果: list[dict] = []
    锁 = threading.Lock()

    def 冲(名: str) -> None:
        屏障.wait()
        r = 闸.写址("像-对撞红", 3, 来源=f"线程:{名}")
        with 锁:
            结果.append({"线程": 名, **r})

    t1 = threading.Thread(target=冲, args=("甲",), name="冲写甲")
    t2 = threading.Thread(target=冲, args=("乙",), name="冲写乙")
    t1.start(); t2.start(); t1.join(timeout=10); t2.join(timeout=10)
    assert not t1.is_alive() and not t2.is_alive(), "冲写线程超时未退出"

    assert len(结果) == 2
    for r in 结果:
        assert r["ok"] is False
        assert r["错码"] == "序空洞未搁", f"败方错码漂移: {r}"
    # 对撞后仍是一张有效洞证、流水仍只有序 1
    视图 = 闸.水位视图("像-对撞红")
    assert 视图["已写序"] == [1]
    assert len(视图["有效洞"]) == 1
    assert 视图["有效洞"][0]["缺口序"] == 2


def test_绕过闸的乱序行被巡检判为无证乱序写成(闸: 序空洞闸) -> None:
    con = 闸._开连接()
    try:
        con.execute(
            "INSERT INTO 序写址流水(像号,序,成时) VALUES('像-旧病灶',1,'t'),('像-旧病灶',3,'t')"
        )
        con.commit()
    finally:
        con.close()

    异常 = 闸.巡检()["异常"]
    assert any(e["类型"] == "无证却乱序写成" and e["像号"] == "像-旧病灶"
               and e["序集"] == [1, 3] and e["缺口"] == [2] for e in 异常)
