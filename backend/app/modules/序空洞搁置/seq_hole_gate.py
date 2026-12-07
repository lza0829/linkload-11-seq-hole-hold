"""序空洞搁置闸（seq_hole_gate）

链装 · 序空洞搁置工程袋（单放：本模块只带标准库，不引用任何邻题袋的
幂等钉、半截票/回滚等料件与料名，边界见下）。

病灶
----
重定位笺写址序号本应紧贴水位（1,2,3,…）。序号从 1 跳到 3 时，缺口序 2
若没有搁住，写址入口继续前冲，乱序偏移就被映像本吃进。

权威钉法（二选一只钉一种，本袋选定第一种）
------------------------------------------
A. 跟重定位笺缺口账「专簿」搁置 —— 本模块自持专簿表 ``序空洞账``，
   空洞证（证号 / 像号 / 缺口序）与搁置态一律以该专簿为唯一权威；
B. 跟写址入口序校验旁注搁置 —— 不采用。

纪律：
* 不向 ``重定位笺`` 写任何空洞态/旁注（重定位笺主写笺行，本袋只只读 JOIN
  它的 ``态`` 做同屏拼列）；不双写，避免缺口序与笺态对不上。
* ``映像本`` / ``符号簿`` / ``段映轨`` 均为旁听来源，本袋不写它们。
* 空洞证按 ``像号`` 隔离：A 像的证绝不给 B 像冲写背书（邻像禁串）。
* 本袋不做同符号重复提交的幂等去重，也不做邻题的半截票与回滚料件。

不变量（由 :class:`序空洞闸` 强制）
----------------------------------
1. 同一像号内，接受的写址序必须自 1 起连续紧贴水位；水位 = 已落流水最大序 + 1。
2. 来序 > 水位 => 出现序空洞：登记/复用空洞证（含 像号、缺口序=水位、证号），
   本次冲写失败闭，错码钉死 ``序空洞未搁``；其后一切越序写址同样搁置。
3. 来序 < 水位（倒序/旧序）同样失败闭，错码仍是 ``序空洞未搁``。
4. 缺口序被正序补齐（写水位序）后，对应空洞证置 ``补``，闸回 ``通``，
   被搁的后续序即可按序写。
5. 空洞证只写一半（``态='半'``、证文截断致 JSON 残缺）经拉起对账即作废
   （``态='废'``）；残证不充当凭证，禁止借半证假冲写；账面空洞水位回翻为空。
6. 任何绕过闸直接落进流水的乱序行，可由 :meth:`序空洞闸.巡检` 查出
   「无证却乱序写成」异常。
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# 钉死的错码与状态词
# ---------------------------------------------------------------------------

错码_序空洞未搁 = "序空洞未搁"
错码_序非法 = "序非法"
错码_库未初始化 = "闸库未初始化"

证态_洞 = "洞"    # 有效空洞证（在账、可被读证/同屏展示）
证态_补 = "补"    # 缺口已补齐，证闭
证态_半 = "半"    # 半写残证（崩溃现场）
证态_废 = "废"    # 拉起对账后作废的残证

闸态_搁 = "搁"
闸态_通 = "通"

# 流水/账表 DDL —— 本袋自有，库内建表幂等。
_DDL = """
CREATE TABLE IF NOT EXISTS 序空洞账(
  证号 TEXT PRIMARY KEY,
  像号 TEXT NOT NULL,
  缺口序 INTEGER NOT NULL,
  跳至序 INTEGER,
  态 TEXT NOT NULL,
  证文 TEXT,
  笺号 TEXT,
  造时 TEXT NOT NULL,
  结时 TEXT
);
CREATE INDEX IF NOT EXISTS idx_空洞账_像缺口 ON 序空洞账(像号, 缺口序, 态);

CREATE TABLE IF NOT EXISTS 序写址流水(
  像号 TEXT NOT NULL,
  序 INTEGER NOT NULL,
  笺号 TEXT,
  偏移 TEXT,
  址值 TEXT,
  证号 TEXT,
  来源 TEXT,
  成时 TEXT NOT NULL,
  PRIMARY KEY(像号, 序)
);

CREATE TABLE IF NOT EXISTS 序闸元(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL);
"""


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def 夹具目录() -> Path:
    """定位 seq_hole_ok / seq_hole_torn 夹具目录。

    优先级：环境变量 ``SEQ_HOLE_FIXTURE_DIR`` → 仓库 ``fixtures/``
    （本文件位于 backend/app/modules/序空洞搁置/ 下，上四级即仓库根）
    → 当前工作目录 ``fixtures/``。
    """
    env = os.environ.get("SEQ_HOLE_FIXTURE_DIR")
    if env:
        return Path(env)
    # 与底座 seed 共用的夹具挂载约定（docker-compose 把 ./fixtures 挂到 /fixtures）
    pref = os.environ.get("预置目录")
    here = Path(__file__).resolve()
    candidates = [
        Path(pref) if pref else None,
        here.parents[4] / "fixtures",
        Path.cwd() / "fixtures",
        here.parents[3] / "fixtures",
    ]
    for cand in candidates:
        if cand is None:
            continue
        if (cand / "seq_hole_ok.json").exists() or (cand / "seq_hole_torn.json").exists():
            return cand
    return here.parents[4] / "fixtures"


def 默认库径() -> Path:
    """默认与链装主库同库（序空洞账是主库内的专簿表）。

    独立脚本/测试可用环境变量 ``SEQ_HOLE_DB`` 指到临时库，或直接给
    :class:`序空洞闸` 传 ``库径``。``app.db`` 仅在可用时惰性导入，
    保证本模块可脱离 FastAPI 单放运行。
    """
    env = os.environ.get("SEQ_HOLE_DB")
    if env:
        return Path(env)
    try:  # pragma: no cover - 取决于运行方式
        from app.db import data_dir  # type: ignore

        return data_dir() / "linkload.db"
    except Exception:
        return Path(os.environ.get("数据目录", "data-smoke")) / "linkload.db"


@dataclass
class 写址回执:
    ok: bool
    错码: str | None
    像号: str
    序: int | None
    水位: int | None = None
    缺口序: int | None = None
    证号: str | None = None
    搁置: bool = False
    事件: str | None = None
    新证: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}


class 序空洞闸:
    """序空洞搁置闸。一个实例一把进程内锁；所有临界段走 BEGIN IMMEDIATE。"""

    def __init__(self, 库径: str | Path | None = None, *, 初始化: bool = True):
        self.库径 = Path(库径) if 库径 is not None else 默认库径()
        self._锁 = threading.RLock()
        if 初始化:
            self.初始化()

    # ------------------------------------------------------------------ 库
    def 初始化(self) -> None:
        self.库径.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(self.库径), timeout=30)
        try:
            con.executescript(_DDL)
            con.commit()
        finally:
            con.close()

    def 清账(self) -> dict[str, Any]:
        """清空本袋三张专簿/流水/元表（链面清匣调用），表保留。"""
        with self._锁:
            with self._写事务() as con:
                for t in ("序空洞账", "序写址流水", "序闸元"):
                    con.execute(f"DELETE FROM {t}")
        return {"ok": True}

    def _开连接(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.库径), timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=30000")
        return con

    @contextmanager
    def _写事务(self):
        con = self._开连接()
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _只读(self) -> sqlite3.Connection:
        con = self._开连接()
        return con

    # ------------------------------------------------------------- 基础查询
    @staticmethod
    def _水位(con: sqlite3.Connection, 像号: str) -> int:
        """下一应写序 = 已落流水最大序 + 1（闸只放连续序，故即紧贴水位）。"""
        row = con.execute(
            "SELECT COALESCE(MAX(序), 0) AS m FROM 序写址流水 WHERE 像号=?",
            (像号,),
        ).fetchone()
        return int(row["m"]) + 1

    @staticmethod
    def _有效洞(con: sqlite3.Connection, 像号: str, 缺口序: int) -> sqlite3.Row | None:
        return con.execute(
            "SELECT * FROM 序空洞账 WHERE 像号=? AND 缺口序=? AND 态=? "
            "ORDER BY 证号 DESC LIMIT 1",
            (像号, 缺口序, 证态_洞),
        ).fetchone()

    def _发证号(self, con: sqlite3.Connection) -> str:
        row = con.execute("SELECT 值 FROM 序闸元 WHERE 键='洞证计数'").fetchone()
        n = int(row["值"]) + 1 if row else 1
        con.execute(
            "INSERT INTO 序闸元(键,值) VALUES('洞证计数',?) "
            "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
            (str(n),),
        )
        return f"洞证-{n:04d}"

    def 读空洞证(
        self,
        证号: str | None = None,
        *,
        像号: str | None = None,
        缺口序: int | None = None,
    ) -> dict[str, Any] | None:
        """读空洞证。可按证号，或按像号(+缺口序)取最新有效证。

        半写残证也能读出，但带 ``残缺=True`` 且 ``有效=False``。
        """
        con = self._只读()
        try:
            if 证号 is not None:
                row = con.execute("SELECT * FROM 序空洞账 WHERE 证号=?", (证号,)).fetchone()
            elif 像号 is not None:
                sql = "SELECT * FROM 序空洞账 WHERE 像号=?"
                args: list[Any] = [像号]
                if 缺口序 is not None:
                    sql += " AND 缺口序=?"
                    args.append(缺口序)
                sql += " ORDER BY 造时 DESC, 证号 DESC LIMIT 1"
                row = con.execute(sql, args).fetchone()
            else:
                return None
            if not row:
                return None
            return self._证行转字典(row)
        finally:
            con.close()

    @staticmethod
    def _证行转字典(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        残 = False
        证体: dict[str, Any] | None = None
        raw = d.get("证文") or ""
        try:
            证体 = json.loads(raw) if raw else None
            if not isinstance(证体, dict):
                残 = True
            else:
                for k in ("证号", "像号", "缺口序"):
                    if 证体.get(k) in (None, ""):
                        残 = True
        except Exception:
            残 = True
        d["证体"] = 证体
        d["残缺"] = 残 or d.get("态") == 证态_半
        d["有效"] = (d.get("态") == 证态_洞) and not d["残缺"]
        return d

    # ------------------------------------------------------------- 写址入口
    def 写址(
        self,
        像号: str,
        序: int,
        *,
        笺号: str | None = None,
        偏移: str | None = None,
        址值: str | None = None,
        证号: str | None = None,
        来源: str = "写址入口",
    ) -> dict[str, Any]:
        """写一次重定位写址（闸的唯一写入口）。

        成功：``{"ok": True, ..., "事件": "正序"|"补洞"}``，流水落一行。
        失败闭：``{"ok": False, "错码": "序空洞未搁", ...}``，流水绝不落
        越序行；跳号时专簿登记/复用空洞证。
        """
        try:
            序 = int(序)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return 写址回执(False, 错码_序非法, 像号, None).to_dict()
        if isinstance(序, bool) or 序 < 1:
            return 写址回执(False, 错码_序非法, 像号, 序).to_dict()

        with self._锁:
            with self._写事务() as con:
                水位 = self._水位(con, 像号)

                if 序 == 水位:
                    洞 = self._有效洞(con, 像号, 水位)
                    关联证 = 洞["证号"] if 洞 else (证号 or None)
                    con.execute(
                        "INSERT INTO 序写址流水"
                        "(像号,序,笺号,偏移,址值,证号,来源,成时) "
                        "VALUES(?,?,?,?,?,?,?,?)",
                        (像号, 序, 笺号, 偏移, 址值, 关联证, 来源, _now()),
                    )
                    事件 = "正序"
                    if 洞:
                        con.execute(
                            "UPDATE 序空洞账 SET 态=?, 结时=? WHERE 证号=?",
                            (证态_补, _now(), 洞["证号"]),
                        )
                        事件 = "补洞"
                    return 写址回执(
                        True, None, 像号, 序, 水位=水位 + 1,
                        缺口序=(洞["缺口序"] if 洞 else None),
                        证号=关联证, 搁置=False, 事件=事件,
                    ).to_dict()

                # 越序：跳前冲（序>水位）或倒序（序<水位）——一律失败闭。
                if 序 > 水位:
                    缺口序 = 水位
                    洞 = self._有效洞(con, 像号, 缺口序)
                    if 洞 is not None:
                        证号 = 洞["证号"]
                        新证 = False
                    else:
                        证号 = self._发证号(con)
                        证体 = {
                            "证号": 证号,
                            "像号": 像号,
                            "缺口序": 缺口序,
                            "跳至序": 序,
                            "造时": _now(),
                            "来源": 来源,
                        }
                        con.execute(
                            "INSERT INTO 序空洞账"
                            "(证号,像号,缺口序,跳至序,态,证文,笺号,造时,结时) "
                            "VALUES(?,?,?,?,?,?,?,?,?)",
                            (
                                证号, 像号, 缺口序, 序, 证态_洞,
                                json.dumps(证体, ensure_ascii=False),
                                笺号, _now(), None,
                            ),
                        )
                        新证 = True
                    return 写址回执(
                        False, 错码_序空洞未搁, 像号, 序, 水位=水位,
                        缺口序=缺口序, 证号=证号, 搁置=True, 新证=新证,
                    ).to_dict()

                return 写址回执(
                    False, 错码_序空洞未搁, 像号, 序, 水位=水位,
                    缺口序=None, 证号=None, 搁置=True, 事件="倒序",
                ).to_dict()

    # ------------------------------------------------------------- 补洞放行
    def 补洞(self, 像号: str, 缺口序: int | None = None) -> dict[str, Any]:
        """补当前缺口：把紧贴水位的缺失序正序写入（写一条即闭该洞证）。

        若给定 ``缺口序`` 但它不等于当前水位（说明洞已不在最前沿），
        仍按水位序补写并在回执里注明。要补整段前缀空洞可循环调用本方法
        或 :meth:`补洞至`。
        """
        con = self._只读()
        try:
            水位 = self._水位(con, 像号)
            开洞 = self._有效洞(con, 像号, 缺口序 if 缺口序 is not None else 水位)
            if 缺口序 is not None and 开洞 is None:
                # 可能缺口锚就是水位本身但证在别的锚；以水位为准补最前缺口。
                开洞 = self._有效洞(con, 像号, 水位)
        finally:
            con.close()
        r = self.写址(像号, 水位, 来源="补洞")
        r["请求缺口序"] = 缺口序
        r["补的序"] = 水位
        return r

    def 补洞至(self, 像号: str, 至序: int) -> list[dict[str, Any]]:
        """把水位起至 ``至序``（含）的所有缺失序逐条正序补齐。"""
        out: list[dict[str, Any]] = []
        for _ in range(max(0, 至序 + 1)):
            con = self._只读()
            try:
                w = self._水位(con, 像号)
            finally:
                con.close()
            if w > 至序:
                break
            out.append(self.写址(像号, w, 来源="补洞至"))
        return out

    # ----------------------------------------------------------- 半写与恢复
    def 半写空洞证(
        self,
        像号: str,
        缺口序: int,
        *,
        跳至序: int | None = None,
        证号: str | None = None,
        笺号: str | None = None,
        砍断比例: float = 0.55,
    ) -> dict[str, Any]:
        """模拟进程在空洞证写入途中崩溃：落一条 ``态='半'``、证文截断的残证。

        真实部署里这对应「证与写址同窗，证写了一半进程拉起」的现场。
        残证必须由 :meth:`恢复对账` 作废，闸绝不承认它。
        """
        with self._锁:
            with self._写事务() as con:
                证号 = 证号 or self._发证号(con)
                完整 = json.dumps(
                    {
                        "证号": 证号,
                        "像号": 像号,
                        "缺口序": int(缺口序),
                        "跳至序": 跳至序,
                        "造时": _now(),
                    },
                    ensure_ascii=False,
                )
                砍点 = max(10, int(len(完整) * 砍断比例))
                残文 = 完整[:砍点]  # 故意截断，JSON 必残缺
                con.execute(
                    "INSERT INTO 序空洞账"
                    "(证号,像号,缺口序,跳至序,态,证文,笺号,造时,结时) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (证号, 像号, int(缺口序), 跳至序, 证态_半, 残文, 笺号, _now(), None),
                )
                return {
                    "ok": True, "证号": 证号, "像号": 像号,
                    "缺口序": int(缺口序), "态": 证态_半,
                    "证文": 残文, "残缺": True,
                }

    def 恢复对账(self) -> dict[str, Any]:
        """拉起对账：把半写/拟写/证文残缺的账行作废（回空），并巡检流水。

        返回作废清单与对账后的水位视图。幂等：重复执行不再产生废证。
        """
        with self._锁:
            with self._写事务() as con:
                残行 = con.execute(
                    "SELECT * FROM 序空洞账 WHERE 态 IN (?,?) "
                    "OR 证文 IS NULL OR 证文=''",
                    (证态_半, "拟"),
                ).fetchall()
                作废: list[dict[str, Any]] = []
                for row in 残行:
                    d = dict(row)
                    原因 = "半写残证" if d.get("态") == 证态_半 else "证文残缺"
                    try:
                        体 = json.loads(d.get("证文") or "")
                        if isinstance(体, dict) and all(体.get(k) for k in ("证号", "像号", "缺口序")):
                            # JSON 完整且字段齐却停在半态，也算半写现场。
                            原因 = "半写未收口"
                        else:
                            原因 = "证文字段不全"
                    except Exception:
                        原因 = "证文截断JSON残缺"
                    con.execute(
                        "UPDATE 序空洞账 SET 态=?, 结时=? WHERE 证号=?",
                        (证态_废, _now(), d["证号"]),
                    )
                    作废.append({
                        "证号": d["证号"], "像号": d["像号"],
                        "缺口序": d["缺口序"], "原态": d["态"], "原因": 原因,
                    })
                异常 = self._巡检连接(con)
                视图 = self._水位视图连接(con, None)
                return {
                    "ok": True,
                    "作废残证": 作废,
                    "作废数": len(作废),
                    "巡检异常": 异常,
                    "水位": 视图,
                }

    # ------------------------------------------------------------- 水位视图
    def 水位视图(self, 像号: str) -> dict[str, Any]:
        """单像水位视图（直接返回该像的视图字典）。"""
        con = self._只读()
        try:
            return self._水位视图连接(con, 像号)[像号]
        finally:
            con.close()

    def 水位总览(self) -> dict[str, dict[str, Any]]:
        """全像水位视图，返回 ``{像号: 视图}`` 映射。"""
        con = self._只读()
        try:
            return self._水位视图连接(con, None)
        finally:
            con.close()

    def _水位视图连接(self, con: sqlite3.Connection, 像号: str | None) -> dict[str, Any]:
        images = [像号] if 像号 is not None else [
            r["像号"] for r in con.execute(
                "SELECT DISTINCT 像号 FROM 序空洞账 UNION SELECT DISTINCT 像号 FROM 序写址流水"
            ).fetchall()
        ]
        out: dict[str, Any] = {}
        for img in images:
            w = self._水位(con, img)
            洞 = con.execute(
                "SELECT * FROM 序空洞账 WHERE 像号=? AND 态=? ORDER BY 缺口序 ASC, 证号 DESC",
                (img, 证态_洞),
            ).fetchall()
            半 = con.execute(
                "SELECT 证号,缺口序 FROM 序空洞账 WHERE 像号=? AND 态=?",
                (img, 证态_半),
            ).fetchall()
            未废 = con.execute(
                "SELECT MAX(缺口序) m FROM 序空洞账 WHERE 像号=? AND 态 NOT IN (?,?)",
                (img, 证态_废, 证态_补),
            ).fetchone()["m"]
            已写 = [r["序"] for r in con.execute(
                "SELECT 序 FROM 序写址流水 WHERE 像号=? ORDER BY 序", (img,)
            ).fetchall()]
            当前 = self._证行转字典(洞[0]) if 洞 else None
            out[img] = {
                "像号": img,
                "序水位": w,                          # 下一应写序
                "空洞水位": int(洞[0]["缺口序"]) if 洞 else None,  # 权威有效洞锚
                "账面空洞水位": int(未废) if 未废 is not None else None,  # 含半证的账面前沿
                "当前证号": 当前["证号"] if 当前 else None,
                "闸态": 闸态_搁 if 洞 else 闸态_通,
                "有效洞": [self._证行转字典(r) for r in 洞],
                "半证": [dict(r) for r in 半],
                "已写序": 已写,
            }
        return out if 像号 is not None else out

    # ------------------------------------------------------------- 巡检/审计
    def 巡检(self) -> dict[str, Any]:
        con = self._只读()
        try:
            return {"ok": True, "异常": self._巡检连接(con)}
        finally:
            con.close()

    @staticmethod
    def _巡检连接(con: sqlite3.Connection) -> list[dict[str, Any]]:
        """查「无证却乱序写成」：流水序集必须恰为 1..k 的连续前缀。"""
        异常: list[dict[str, Any]] = []
        imgs = [r["像号"] for r in con.execute(
            "SELECT DISTINCT 像号 FROM 序写址流水"
        ).fetchall()]
        for img in imgs:
            seqs = [r["序"] for r in con.execute(
                "SELECT 序 FROM 序写址流水 WHERE 像号=? ORDER BY 序", (img,)
            ).fetchall()]
            if seqs and seqs != list(range(1, len(seqs) + 1)):
                异常.append({
                    "类型": "无证却乱序写成",
                    "像号": img,
                    "序集": seqs,
                    "缺口": sorted(set(range(1, max(seqs) + 1)) - set(seqs)),
                })
        return 异常

    # ------------------------------------------------------------- 缺口账导出
    def 缺口账行(self, *, 像号: str | None = None) -> list[dict[str, Any]]:
        """缺口账专簿行，只读 LEFT JOIN 重定位笺取笺态（同屏拼列，不回写）。"""
        con = self._只读()
        try:
            has_笺 = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='重定位笺'"
            ).fetchone()
            if has_笺:
                sql = (
                    "SELECT k.证号 AS 空洞证号, k.像号 AS 像号, k.缺口序 AS 缺口序, "
                    "k.跳至序 AS 跳至序, k.态 AS 证态, k.笺号 AS 笺号, "
                    "k.造时 AS 造时, k.结时 AS 结时, k.证文 AS 证文, "
                    "n.态 AS 笺态, n.符号 AS 笺符号, n.偏移 AS 笺偏移 "
                    "FROM 序空洞账 k LEFT JOIN 重定位笺 n ON n.笺号 = k.笺号 "
                )
                args: list[Any] = []
                if 像号:
                    sql += "WHERE k.像号=? "
                    args.append(像号)
                sql += "ORDER BY k.造时 ASC, k.证号 ASC"
                return [dict(r) for r in con.execute(sql, args).fetchall()]
            sql = (
                "SELECT 证号 AS 空洞证号, 像号, 缺口序, 跳至序, 态 AS 证态, "
                "笺号, 造时, 结时, 证文 FROM 序空洞账 "
            )
            args = []
            if 像号:
                sql += "WHERE 像号=? "
                args.append(像号)
            sql += "ORDER BY 造时 ASC, 证号 ASC"
            rows = [dict(r) for r in con.execute(sql, args).fetchall()]
            for r in rows:
                r["笺态"] = None
                r["笺符号"] = None
                r["笺偏移"] = None
            return rows
        finally:
            con.close()

    def 缺口账页(
        self, *, 页: int = 1, 每页: int = 20, 像号: str | None = None
    ) -> dict[str, Any]:
        """缺口序与笺态同屏、可翻页的读模型。"""
        页 = max(1, int(页))
        每页 = max(1, min(int(每页), 200))
        全部 = self.缺口账行(像号=像号)
        总数 = len(全部)
        总页 = max(1, (总数 + 每页 - 1) // 每页)
        页 = min(页, 总页)
        start = (页 - 1) * 每页
        return {
            "行": 全部[start:start + 每页],
            "总数": 总数,
            "页": 页,
            "每页": 每页,
            "总页": 总页,
            "同屏列": ["空洞证号", "像号", "缺口序", "证态", "笺号", "笺态", "笺符号", "造时"],
        }

    def 导出缺口账(self, 目标路径: str | Path | None = None) -> dict[str, Any]:
        """导出缺口账为 JSON（默认写到库旁 ``缺口账导出.json``）。"""
        行 = self.缺口账行()
        if 目标路径 is None:
            目标路径 = self.库径.parent / "缺口账导出.json"
        目标 = Path(目标路径)
        目标.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "导出时": _now(),
            "库径": str(self.库径),
            "权威": "专簿:序空洞账",
            "行数": len(行),
            "账": 行,
        }
        目标.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "导出路径": str(目标), "行数": len(行), "账": 行}

    def 链核位列(self) -> list[dict[str, Any]]:
        """链核位拼列：像号、空洞证有无、缺口序、笺态（四源旁听拼列）。

        像号来源并集：序空洞账 / 序写址流水 / 映像本（旁听主像册）。
        笺态来自空洞证登记时挂的笺号 LEFT JOIN 重定位笺（主写笺行）。
        """
        con = self._只读()
        try:
            images = {
                r["像号"] for r in con.execute("SELECT DISTINCT 像号 FROM 序空洞账")
            } | {
                r["像号"] for r in con.execute("SELECT DISTINCT 像号 FROM 序写址流水")
            }
            has_img = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='映像本'"
            ).fetchone()
            if has_img:
                images |= {r["像号"] for r in con.execute("SELECT DISTINCT 像号 FROM 映像本")}
            has_笺 = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='重定位笺'"
            ).fetchone()
            out: list[dict[str, Any]] = []
            for img in sorted(images):
                洞 = self._有效洞(con, img, self._水位(con, img))
                # 注意：_有效洞 按水位锚查；若洞锚与水位不同（多洞），取该像最新有效洞。
                if 洞 is None:
                    洞 = con.execute(
                        "SELECT * FROM 序空洞账 WHERE 像号=? AND 态=? "
                        "ORDER BY 缺口序 ASC LIMIT 1",
                        (img, 证态_洞),
                    ).fetchone()
                笺态 = None
                笺号 = 洞["笺号"] if 洞 is not None else None
                if 笺号 and has_笺:
                    jr = con.execute(
                        "SELECT 态 FROM 重定位笺 WHERE 笺号=?", (笺号,)
                    ).fetchone()
                    if jr:
                        笺态 = jr["态"]
                视图 = self._水位视图连接(con, img)[img]
                out.append({
                    "像号": img,
                    "空洞证": "有" if 洞 is not None else "无",
                    "证号": 洞["证号"] if 洞 is not None else None,
                    "缺口序": int(洞["缺口序"]) if 洞 is not None else None,
                    "笺号": 笺号,
                    "笺态": 笺态,
                    "闸态": 视图["闸态"],
                    "序水位": 视图["序水位"],
                })
            return out
        finally:
            con.close()

    # ------------------------------------------------------------- 邻像禁串
    def 邻像巡检(self) -> dict[str, Any]:
        """核验证/流水不跨像串用，并对导出账做邻像禁串复测。"""
        con = self._只读()
        try:
            串: list[dict[str, Any]] = []
            # 流水主键即(像号,序)，理论无串；查证号被别的像流水引用。
            rows = con.execute(
                "SELECT f.像号 AS 流像, f.证号 AS 证号, k.像号 AS 证像 "
                "FROM 序写址流水 f JOIN 序空洞账 k ON k.证号=f.证号 "
                "WHERE f.证号 IS NOT NULL AND f.像号<>k.像号"
            ).fetchall()
            for r in rows:
                串.append({"类型": "证号跨像引用", **dict(r)})
            return {"ok": not 串, "串用": 串, "核位": self.链核位列()}
        finally:
            con.close()


def 复测邻像禁串(导出账: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """对导出缺口账逐行复测：每行证号只属于本行像号，且同证号不出现多像。"""
    账 = list(导出账)
    证像: dict[str, set[str]] = {}
    问题: list[dict[str, Any]] = []
    for r in 账:
        证 = r.get("空洞证号") or r.get("证号")
        像 = r.get("像号")
        if not 证:
            continue
        证像.setdefault(证, set()).add(像)
    for 证, 像集 in 证像.items():
        if len(像集) > 1:
            问题.append({"类型": "一证多像", "证号": 证, "像号集": sorted(像集)})
    # 账内缺口序在同一像内不得有两条未闭有效洞互相矛盾（由闸保证，导出再核）。
    return {"ok": not 问题, "问题": 问题, "账行数": len(账)}


# ---------------------------------------------------------------------------
# 种子 / 夹具注入（seed 缺口序可注入）
# ---------------------------------------------------------------------------

def 种子连续(闸: 序空洞闸, 像号: str, 至序: int, *, 笺号前缀: str | None = None) -> list[dict]:
    """把 1..至序 全部正序写进闸流水（模拟已正常搁住的前序）。"""
    rs = []
    for s in range(1, 至序 + 1):
        笺号 = f"{笺号前缀}-{s:04d}" if 笺号前缀 else None
        rs.append(闸.写址(像号, s, 笺号=笺号, 偏移=f"0x{0x10 + s * 8:02x}", 来源="种子连续"))
    return rs


def 注入跳号(
    闸: 序空洞闸,
    像号: str,
    缺口序: int = 2,
    *,
    跳至序: int | None = None,
    笺号: str | None = None,
) -> dict[str, Any]:
    """seed 缺口序可注入：先正序写到 ``缺口序-1``，再以跳号冲 ``跳至序``。

    默认跳至 = 缺口序 + 1（恰好缺 ``缺口序`` 一个）。缺口序=1 即前缀空洞
    （首写就跳，前面 1..跳至-1 全缺）。返回跳号冲写回执（必为失败闭）。
    """
    缺口序 = int(缺口序)
    if 缺口序 < 1:
        raise ValueError("缺口序必须 >= 1")
    if 跳至序 is None:
        跳至序 = 缺口序 + 1
    跳至序 = int(跳至序)
    if 跳至序 <= 缺口序:
        raise ValueError("跳至序必须大于缺口序")
    种子连续(闸, 像号, 缺口序 - 1)
    return 闸.写址(像号, 跳至序, 笺号=笺号, 偏移="0x??", 来源="注入跳号")


def 载入夹具(闸: 序空洞闸, 名: str, *, 目录: str | Path | None = None) -> dict[str, Any]:
    """载入 ``seq_hole_ok`` / ``seq_hole_torn`` 夹具并按剧本回放。

    夹具 JSON 约定见 fixtures/seq_hole_*.json。返回回放报告。
    """
    目录 = Path(目录) if 目录 else 夹具目录()
    path = 目录 / f"{名}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    像号 = data["像号"]
    报告: dict[str, Any] = {"夹具": 名, "文件": str(path), "像号": 像号, "步骤": []}

    for s in data.get("已写序列", data.get("序列", [])):
        r = 闸.写址(像号, int(s), 来源=f"夹具:{名}")
        报告["步骤"].append({"动作": "正序写", "序": s, "ok": r["ok"], "事件": r.get("事件")})

    gap = data.get("缺口序")
    if data.get("半写证") and gap is not None:
        # 砍半现场：跳号冲写与空洞证登记同在一个窗口、证写了一半进程拉起，
        # 正常发证路径没有走完——只留下态='半'的残证，跳号写址未落流水。
        for jump in data.get("注入序列", []):
            报告["步骤"].append({
                "动作": "跳号冲写(同窗崩溃未落)", "序": jump,
                "ok": False, "错码": data.get("期望错码", 错码_序空洞未搁),
                "缺口序": int(gap),
            })
        t = 闸.半写空洞证(
            像号, int(gap), 跳至序=int(data.get("跳至序", int(gap) + 1)),
            证号=data.get("残证号"),
        )
        报告["步骤"].append({"动作": "半写空洞证", **{k: t[k] for k in ("证号", "缺口序", "态", "残缺")}})
    else:
        for jump in data.get("注入序列", []):
            r = 闸.写址(像号, int(jump), 来源=f"夹具:{名}")
            报告["步骤"].append({
                "动作": "跳号冲写", "序": jump, "ok": r["ok"],
                "错码": r.get("错码"), "缺口序": r.get("缺口序"), "证号": r.get("证号"),
            })

    报告["水位"] = 闸.水位视图(像号)
    return 报告


# ---------------------------------------------------------------------------
# 可选 FastAPI 挂载（懒导入，保证本模块被测试导入时不依赖 fastapi）
# ---------------------------------------------------------------------------

def 挂载空洞路由(app: Any) -> None:
    """把序空洞闸的 HTTP 面挂到现有 FastAPI app（/api/空洞*、/api/缺口账*）。

    约定与底座一致：业务失败也回 200 + ``{"ok": false, "错码": ...}``，
    由前端按 ``ok/错码`` 渲染红牌；仅参数级 422 交给 FastAPI。
    """
    from fastapi import Body

    def _闸() -> 序空洞闸:
        return 序空洞闸()

    @app.post("/api/空洞清匣")
    def _空洞清匣():
        return _闸().清账()

    @app.post("/api/空洞注入跳号")
    def _空洞注入(body: dict = Body(default={})):
        闸 = _闸()
        return 注入跳号(
            闸,
            body.get("像号", "像-空洞"),
            int(body.get("缺口序", 2)),
            跳至序=body.get("跳至序"),
            笺号=body.get("笺号"),
        )

    @app.post("/api/空洞写址")
    def _空洞写址(body: dict = Body(...)):
        闸 = _闸()
        return 闸.写址(
            body["像号"], int(body["序"]),
            笺号=body.get("笺号"), 偏移=body.get("偏移"), 址值=body.get("址值"),
            证号=body.get("证号"), 来源="http:空洞写址",
        )

    @app.get("/api/空洞证")
    def _空洞证(证号: str | None = None, 像号: str | None = None):
        return _闸().读空洞证(证号, 像号=像号) or {"ok": False, "错码": "无证"}

    @app.post("/api/空洞证半写")
    def _空洞证半写(body: dict = Body(...)):
        return _闸().半写空洞证(
            body["像号"], int(body["缺口序"]),
            跳至序=body.get("跳至序"), 证号=body.get("证号"), 笺号=body.get("笺号"),
        )

    @app.post("/api/空洞恢复对账")
    def _空洞恢复():
        return _闸().恢复对账()

    @app.post("/api/空洞补洞")
    def _空洞补洞(body: dict = Body(...)):
        闸 = _闸()
        if body.get("至序") is not None:
            return {"ok": True, "补写": 闸.补洞至(body["像号"], int(body["至序"]))}
        return 闸.补洞(body["像号"], body.get("缺口序"))

    @app.get("/api/缺口账")
    def _缺口账(页: int = 1, 每页: int = 20, 像号: str | None = None):
        return _闸().缺口账页(页=页, 每页=每页, 像号=像号)

    @app.post("/api/导出缺口账")
    def _导出缺口账(body: dict = Body(default={})):
        return _闸().导出缺口账(body.get("路径"))

    @app.get("/api/空洞链核位")
    def _空洞链核位():
        闸 = _闸()
        return {"ok": True, "空洞位": 闸.链核位列(), "邻像巡检": 闸.邻像巡检()}


# 英文别名（便于跨袋/外部核验按 seq_hole_gate  naming 引用；权威实现仍是中文类）
SeqHoleGate = 序空洞闸
ERROR_SEQ_HOLE_UNHELD = 错码_序空洞未搁
