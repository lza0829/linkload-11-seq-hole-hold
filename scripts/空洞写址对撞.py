#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/空洞写址对撞.py —— 序空洞 · 真双线程冲写对撞（失败闭点验）。

对撞剧本
========
1. 同一张像 ``像-对撞-A``，先正序落笺序 1（水位=2，缺口序 2 未登记）；
2. 两个真实线程用 ``threading.Barrier(2)`` 同点冲写跳号序 3（1→3，缺口 2）；
3. 进程内锁 + SQLite BEGIN IMMEDIATE 把「查水位→登记空洞证→拒写」钉成临界段：
   双方都必须失败闭，败方错码钉死 ``序空洞未搁``，对撞只落一张权威空洞证，
   乱序序 3 绝不进写址流水（映像本吃不到乱序偏移）；
4. 八线程风暴复测；邻像 B 独立成洞，导出缺口账后做邻像禁串复测；
5. 补洞放行，证明闸是「搁住」而非「死锁」。

退出码：全部点验通过 0，否则 1。仅依赖标准库 + seq_hole_gate 工程袋。
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
from pathlib import Path

脚本目录 = Path(__file__).resolve().parent
后端目录 = 脚本目录.parent / "backend"
if str(后端目录) not in sys.path:
    sys.path.insert(0, str(后端目录))

from app.modules.序空洞搁置.seq_hole_gate import (  # noqa: E402
    错码_序空洞未搁,
    序空洞闸,
    注入跳号,
    复测邻像禁串,
)


class 点验簿:
    def __init__(self) -> None:
        self.通过 = 0
        self.失败: list[str] = []

    def 查(self, 名: str, 条件: bool, 证据: str = "") -> None:
        if 条件:
            self.通过 += 1
            print(f"  [通过] {名}" + (f" —— {证据}" if 证据 else ""))
        else:
            self.失败.append(名)
            print(f"  [失败] {名}" + (f" —— {证据}" if 证据 else ""))


def _冲(闸: 序空洞闸, 像号: str, 序: int, 名: str, 屏障: threading.Barrier,
        回执: list[dict], 锁: threading.Lock, 笺号: str | None = None) -> None:
    屏障.wait()  # 保证两个线程在同一时刻撞进闸口
    r = 闸.写址(像号, 序, 笺号=笺号, 来源=f"对撞线程:{名}")
    with 锁:
        回执.append({"线程": 名, **r})


def main() -> int:
    print("=" * 72)
    print("空洞写址对撞 · 真双线程冲写失败闭点验")
    print("=" * 72)

    产物目录 = Path(tempfile.mkdtemp(prefix="seq_hole_对撞_"))
    库径 = 产物目录 / "空洞对撞.db"
    print(f"产物目录: {产物目录}")
    print(f"闸库:     {库径}")
    闸 = 序空洞闸(库径=库径)
    P = 点验簿()

    # ---- 阶段一：真双线程同点首冲 1→3（缺口序 2 尚无证人） ----------------
    像A = "像-对撞-A"
    种子 = 闸.写址(像A, 1, 笺号="笺-0001", 偏移="0x10", 来源="对撞种子")
    P.查("种子笺序1正写落账", 种子["ok"] is True, json.dumps(种子, ensure_ascii=False))

    屏障 = threading.Barrier(2)
    回执: list[dict] = []
    锁 = threading.Lock()
    t甲 = threading.Thread(target=_冲, args=(闸, 像A, 3, "甲", 屏障, 回执, 锁, "笺-冲甲"))
    t乙 = threading.Thread(target=_冲, args=(闸, 像A, 3, "乙", 屏障, 回执, 锁, "笺-冲乙"))
    t甲.start(); t乙.start()
    t甲.join(timeout=15); t乙.join(timeout=15)
    P.查("双线程均正常退出", not t甲.is_alive() and not t乙.is_alive())
    P.查("双冲双双失败闭", len(回执) == 2 and all(r["ok"] is False for r in 回执),
         json.dumps(回执, ensure_ascii=False))
    P.查("败方错码钉死=序空洞未搁",
         all(r.get("错码") == 错码_序空洞未搁 for r in 回执),
         "；".join(f"{r['线程']}:{r.get('错码')}" for r in 回执))

    证号集 = {r.get("证号") for r in 回执}
    视图A = 闸.水位视图(像A)
    P.查("对撞只登一张权威空洞证", len(证号集) == 1 and len(视图A["有效洞"]) == 1,
         f"证号集={证号集}")
    P.查("乱序序3未落写址流水（映像本吃不到乱序偏移）", 视图A["已写序"] == [1],
         f"已写序={视图A['已写序']}")
    证号 = next(iter(证号集))
    证 = 闸.读空洞证(证号)
    P.查("空洞证三要素齐全(像号/缺口序/证号)",
         证 is not None and 证["像号"] == 像A and 证["缺口序"] == 2 and 证["证号"] == 证号,
         json.dumps({k: 证.get(k) for k in ("证号", "像号", "缺口序", "态")} if 证 else None,
                    ensure_ascii=False))
    P.查("闸态搁、空洞水位=缺口序2", 视图A["闸态"] == "搁" and 视图A["空洞水位"] == 2)

    # ---- 阶段二：八线程风暴同冲序 3（新像 C，首触发证竞态） ----------------
    像C = "像-对撞-风暴C"
    闸.写址(像C, 1, 来源="风暴种子")
    n = 8
    屏 = threading.Barrier(n)
    风暴回执: list[dict] = []
    锁2 = threading.Lock()
    线程 = [threading.Thread(target=_冲,
                             args=(闸, 像C, 3, f"风{i}", 屏, 风暴回执, 锁2))
            for i in range(n)]
    for t in 线程:
        t.start()
    for t in 线程:
        t.join(timeout=20)
    P.查("八线程风暴全部退出", all(not t.is_alive() for t in 线程))
    P.查("风暴八方全部失败闭且错码不漂移",
         len(风暴回执) == n and all(r["ok"] is False and r["错码"] == "序空洞未搁"
                                    for r in 风暴回执))
    视图C = 闸.水位视图(像C)
    P.查("风暴后仍只一张有效证、流水仍仅序1",
         len(视图C["有效洞"]) == 1 and 视图C["已写序"] == [1],
         f"有效证={len(视图C['有效洞'])} 已写={视图C['已写序']}")

    # ---- 阶段三：邻像 B 独立成洞 → 导出缺口账 → 邻像禁串复测 ---------------
    像B = "像-对撞-邻B"
    邻跳 = 注入跳号(闸, 像B, 缺口序=2, 笺号="笺-邻B冲")
    P.查("邻像B同样被搁且错码钉死",
         邻跳["ok"] is False and 邻跳["错码"] == "序空洞未搁" and 邻跳["缺口序"] == 2)

    导出路径 = 产物目录 / "缺口账_对撞.json"
    导出 = 闸.导出缺口账(导出路径)
    P.查("缺口账已导出", 导出["ok"] and Path(导出["导出路径"]).exists(),
         f"行数={导出['行数']} 路径={导出['导出路径']}")
    复测 = 复测邻像禁串(导出["账"])
    P.查("导出缺口账后复测邻像禁串", 复测["ok"] is True,
         f"账行数={复测['账行数']} 问题={复测['问题']}")
    巡检 = 闸.邻像巡检()
    P.查("闸内邻像巡检无跨像串证", 巡检["ok"] is True and 巡检["串用"] == [])
    P.查("A像水位未被邻像污染", 闸.水位视图(像A)["已写序"] == [1])
    P.查("B像持有自己的缺口证",
         闸.水位视图(像B)["当前证号"] == 邻跳["证号"]
         and 闸.水位视图(像B)["空洞水位"] == 2)

    # 同屏拼列：链核位四源（像号/空洞证有无/缺口序/笺态）
    核位 = {r["像号"]: r for r in 闸.链核位列()}
    P.查("链核位列含A像 有证/缺口2",
         核位[像A]["空洞证"] == "有" and 核位[像A]["缺口序"] == 2,
         json.dumps(核位.get(像A), ensure_ascii=False))

    # ---- 阶段四：补洞放行（闸是搁住，不是卡死） ----------------------------
    补 = 闸.补洞(像A)
    P.查("A补缺口序2转绿(证置补)", 补["ok"] is True and 补["事件"] == "补洞" and 补["补的序"] == 2)
    放3 = 闸.写址(像A, 3, 笺号="笺-冲甲", 来源="补洞后放行")
    P.查("A补洞后原跳序3放行写绿", 放3["ok"] is True and 放3["事件"] == "正序",
         json.dumps(放3, ensure_ascii=False))
    视图A2 = 闸.水位视图(像A)
    P.查("A最终流水连续1,2,3且闸回通",
         视图A2["已写序"] == [1, 2, 3] and 视图A2["闸态"] == "通" and 视图A2["空洞水位"] is None)
    P.查("全库巡检无无证乱序写成", 闸.巡检()["异常"] == [])

    # ---- 汇总 ---------------------------------------------------------------
    print("-" * 72)
    print(f"点验合计：通过 {P.通过} 项，失败 {len(P.失败)} 项")
    if P.失败:
        print("失败项：" + "；".join(P.失败))
        print("结论：对撞失败闭点验未通过 ❌")
        return 1
    print("结论：真双线程冲写对撞全部失败闭，败方错码钉死，邻像禁串，补洞可放行 ✅")
    print(f"证据留存：{产物目录}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
