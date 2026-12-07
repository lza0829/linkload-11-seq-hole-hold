# -*- coding: utf-8 -*-
"""test_补洞后可写绿.py —— 绿线：补齐缺口序后，被搁写址按序放行，正例全绿。

覆盖工单「路径 空洞搁置→补洞可写」与「补洞后正例须绿」：
1. 夹具 seq_hole_ok：连续 1..6 全绿、无洞证、闸态通；
2. 跳号被搁 → 补缺口序 2（补洞）→ 洞证置「补」→ 原跳序 3、4 依次写绿；
3. 前缀空洞可逐序补洞至跳点，之后正序全绿；
4. 缺口序与笺态同屏（缺口账页 JOIN 重定位笺），且分页可翻、列齐全；
5. 导出缺口账后邻像禁串复测通过。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.modules.序空洞搁置.seq_hole_gate import (  # noqa: E402
    复测邻像禁串,
    序空洞闸,
    注入跳号,
    载入夹具,
)


@pytest.fixture()
def 闸(tmp_path: Path) -> 序空洞闸:
    return 序空洞闸(库径=tmp_path / "seq_hole_green.db")


def _挂重定位笺旁听表(闸: 序空洞闸, 笺号: str, 态: str = "待") -> None:
    """在闸库里建链装主库的重定位笺表并插一行（模拟主写笺行，闸只旁听 JOIN）。"""
    con = 闸._开连接()
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS 重定位笺("
            "笺号 TEXT PRIMARY KEY, 符号 TEXT, 偏移 TEXT, 态 TEXT)"
        )
        con.execute(
            "INSERT OR REPLACE INTO 重定位笺(笺号,符号,偏移,态) VALUES(?,?,?,?)",
            (笺号, "_start", "0x10", 态),
        )
        con.commit()
    finally:
        con.close()


def test_夹具seq_hole_ok_连续序全绿无洞证(闸: 序空洞闸) -> None:
    报告 = 载入夹具(闸, "seq_hole_ok")
    正步 = [s for s in 报告["步骤"] if s["动作"] == "正序写"]
    assert len(正步) == 6
    assert all(s["ok"] is True for s in 正步)

    视图 = 闸.水位视图("像-seq-hole-ok")
    assert 视图["已写序"] == [1, 2, 3, 4, 5, 6]
    assert 视图["闸态"] == "通"
    assert 视图["空洞水位"] is None
    assert 视图["有效洞"] == []
    assert 闸.缺口账行() == []
    assert 闸.巡检()["异常"] == []


def test_补洞后被搁序依次转绿_证闭账平(闸: 序空洞闸) -> None:
    r = 注入跳号(闸, "像-绿主", 缺口序=2, 笺号="笺-冲3")
    assert r["ok"] is False and r["错码"] == "序空洞未搁"
    _挂重定位笺旁听表(闸, "笺-冲3", 态="待")

    # 同屏：搁置当下，缺口序 2 与冲写笺态「待」在同一账页行
    页 = 闸.缺口账页(页=1, 每页=20)
    assert 页["总数"] == 1
    行 = 页["行"][0]
    assert 行["缺口序"] == 2
    assert 行["像号"] == "像-绿主"
    assert 行["空洞证号"] == r["证号"]
    assert 行["笺号"] == "笺-冲3"
    assert 行["笺态"] == "待"  # 重定位笺主写：冲写被搁，笺仍待写

    # 补洞：把缺口序 2 正序写入
    补 = 闸.补洞("像-绿主")
    assert 补["ok"] is True
    assert 补["事件"] == "补洞"
    assert 补["补的序"] == 2

    证 = 闸.读空洞证(r["证号"])
    assert 证["态"] == "补" and 证["有效"] is False

    # 原跳号序 3 与后续 4 现在按序写绿；重定位笺由主写侧翻成「写」
    r3 = 闸.写址("像-绿主", 3, 笺号="笺-冲3", 偏移="0x18")
    r4 = 闸.写址("像-绿主", 4, 笺号="笺-4", 偏移="0x20")
    assert r3["ok"] is True and r3["事件"] == "正序"
    assert r4["ok"] is True

    con = 闸._开连接()
    try:
        con.execute("UPDATE 重定位笺 SET 态='写' WHERE 笺号=?", ("笺-冲3",))
        con.commit()
    finally:
        con.close()

    视图 = 闸.水位视图("像-绿主")
    assert 视图["已写序"] == [1, 2, 3, 4]
    assert 视图["闸态"] == "通"
    assert 视图["空洞水位"] is None
    assert 闸.巡检()["异常"] == []

    # 导出缺口账：证已补，同屏笺态随主写翻为「写」
    导出 = 闸.导出缺口账()
    assert 导出["ok"] is True and Path(导出["导出路径"]).exists()
    账行 = 导出["账"]
    assert len(账行) == 1
    assert 账行[0]["证态"] == "补"
    assert 账行[0]["笺态"] == "写"
    复测 = 复测邻像禁串(账行)
    assert 复测["ok"] is True and 复测["问题"] == []


def test_前缀空洞逐序补至跳点后全绿(闸: 序空洞闸) -> None:
    r = 闸.写址("像-绿前缀", 3)  # 缺 1、2
    assert r["错码"] == "序空洞未搁" and r["缺口序"] == 1

    补写 = 闸.补洞至("像-绿前缀", 至序=2)
    assert [x["序"] for x in 补写] == [1, 2]
    assert all(x["ok"] for x in 补写)

    r3 = 闸.写址("像-绿前缀", 3)
    assert r3["ok"] is True
    assert 闸.水位视图("像-绿前缀")["已写序"] == [1, 2, 3]


def test_缺口账分页可翻_多像多证不串页(闸: 序空洞闸) -> None:
    期望缺口 = {}
    for i in range(1, 4):
        gap = i + 1
        期望缺口[f"像-页{i}"] = gap
        注入跳号(闸, f"像-页{i}", 缺口序=gap)
    # 共 3 张有效洞证，每页 2 条 => 2 页
    p1 = 闸.缺口账页(页=1, 每页=2)
    p2 = 闸.缺口账页(页=2, 每页=2)
    assert p1["总数"] == 3 and p1["总页"] == 2
    assert len(p1["行"]) == 2 and len(p2["行"]) == 1
    证集1 = {r["空洞证号"] for r in p1["行"]}
    证集2 = {r["空洞证号"] for r in p2["行"]}
    assert 证集1.isdisjoint(证集2)
    for r in p1["行"] + p2["行"]:
        assert "缺口序" in p1["同屏列"] and "笺态" in p1["同屏列"]
        assert r["缺口序"] == 期望缺口[r["像号"]]


def test_链核位列含像号_空洞证有无_缺口序_笺态(闸: 序空洞闸) -> None:
    注入跳号(闸, "像-核位绿", 缺口序=2, 笺号="笺-核")
    _挂重定位笺旁听表(闸, "笺-核", 态="待")

    位 = 闸.链核位列()
    行 = next(x for x in 位 if x["像号"] == "像-核位绿")
    assert 行["空洞证"] == "有"
    assert 行["缺口序"] == 2
    assert 行["证号"] and 行["笺号"] == "笺-核"
    assert 行["笺态"] == "待"
    assert 行["闸态"] == "搁"
