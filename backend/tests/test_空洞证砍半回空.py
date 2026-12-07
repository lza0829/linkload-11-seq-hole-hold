# -*- coding: utf-8 -*-
"""test_空洞证砍半回空.py —— 空洞证半写（砍半）后拉起对账，残证作废、水位回翻。

工单要点：
* 空洞证在写证窗口中途被砍断（态='半'、证文截断 JSON 残缺）；
* 进程拉起后对账必须把残证置「废」，账面空洞水位从缺口序回翻为空；
* 半证一律不是有效凭证（``有效=False``），读证能标出残缺；
* 对账幂等；流水始终只有正序前缀，巡检无「无证却乱序写成」；
* 导出的缺口账保留半证→废证的痕迹，且邻像禁串复测通过。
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
    载入夹具,
)

IMG = "像-seq-hole-torn"
残证号 = "洞证-torn-01"


@pytest.fixture()
def 闸(tmp_path: Path) -> 序空洞闸:
    return 序空洞闸(库径=tmp_path / "seq_hole_torn.db")


def test_夹具seq_hole_torn_留下砍半残证(闸: 序空洞闸) -> None:
    报告 = 载入夹具(闸, "seq_hole_torn")
    assert 报告["夹具"] == "seq_hole_torn"

    残 = 闸.读空洞证(残证号)
    assert 残 is not None
    assert 残["态"] == "半"
    assert 残["残缺"] is True
    assert 残["有效"] is False
    assert 残["像号"] == IMG and 残["缺口序"] == 2
    # 截断证文不是合法 JSON
    import json
    with pytest.raises(Exception):
        json.loads(残["证文"])

    视图 = 闸.水位视图(IMG)
    assert 视图["已写序"] == [1]          # 跳号写址未落
    assert 视图["空洞水位"] is None       # 权威有效洞：无
    assert 视图["账面空洞水位"] == 2       # 残证仍占账面前沿（待回翻）
    assert len(视图["半证"]) == 1


def test_拉起对账_残证作废_空洞水位回翻(闸: 序空洞闸) -> None:
    载入夹具(闸, "seq_hole_torn")

    # 用同一个库新建闸实例，模拟进程拉起
    拉起的闸 = 序空洞闸(库径=闸.库径)
    回执 = 拉起的闸.恢复对账()

    assert 回执["ok"] is True
    assert 回执["作废数"] == 1
    废 = 回执["作废残证"][0]
    assert 废["证号"] == 残证号
    assert 废["像号"] == IMG and 废["缺口序"] == 2
    assert "残缺" in 废["原因"] or "半写" in 废["原因"]

    后 = 拉起的闸.水位视图(IMG)
    assert 后["账面空洞水位"] is None, "空洞水位必须从 2 回翻为空"
    assert 后["空洞水位"] is None
    assert 后["当前证号"] is None
    assert 后["半证"] == []

    残 = 拉起的闸.读空洞证(残证号)
    assert 残["态"] == "废"
    assert 残["有效"] is False

    assert 拉起的闸.巡检()["异常"] == []


def test_对账幂等_重复拉起不再作废(闸: 序空洞闸) -> None:
    载入夹具(闸, "seq_hole_torn")
    assert 闸.恢复对账()["作废数"] == 1
    二次 = 闸.恢复对账()
    assert 二次["作废数"] == 0
    assert 闸.读空洞证(残证号)["态"] == "废"


def test_半证不得充当凭证_禁假冲写(闸: 序空洞闸) -> None:
    载入夹具(闸, "seq_hole_torn")
    闸.恢复对账()  # 残证已废，账上无有效证

    # 即便调用方拿着残证号声称「有证」，冲写序 3 仍必须失败闭
    r = 闸.写址(IMG, 3, 证号=残证号, 来源="假冲写")
    assert r["ok"] is False
    assert r["错码"] == "序空洞未搁"
    assert r["缺口序"] == 2
    assert r["证号"] is not None and r["证号"] != 残证号, "闸应当场补登新的有效洞证，而非认残证"

    assert 闸.水位视图(IMG)["已写序"] == [1]
    assert 闸.巡检()["异常"] == []


def test_导出账保留半写到废痕迹_邻像禁串(闸: 序空洞闸) -> None:
    载入夹具(闸, "seq_hole_torn")
    闸.恢复对账()
    导出 = 闸.导出缺口账()
    账 = 导出["账"]
    assert len(账) == 1
    assert 账[0]["空洞证号"] == 残证号
    assert 账[0]["证态"] == "废"
    assert 复测邻像禁串(账)["ok"] is True

    # 邻像另立一洞，导出后复测两像不串
    from app.modules.序空洞搁置.seq_hole_gate import 注入跳号
    邻 = 注入跳号(闸, "像-邻像", 缺口序=1, 跳至序=2)  # 邻像前缀空洞
    assert 邻["错码"] == "序空洞未搁"
    再导 = 闸.导出缺口账()["账"]
    assert 复测邻像禁串(再导)["ok"] is True
    核 = 闸.邻像巡检()
    assert 核["ok"] is True and 核["串用"] == []
    像集 = {r["像号"] for r in 再导}
    assert IMG in 像集 and "像-邻像" in 像集
