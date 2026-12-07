"""序空洞搁置袋（seq_hole_gate）。

权威钉法：空洞账权威 = 本袋自持专簿表 ``序空洞账``（专簿搁置），
不写重定位笺旁注、不双写。实现见 ``seq_hole_gate.py``。
"""

from .seq_hole_gate import (
    ERROR_SEQ_HOLE_UNHELD,
    SeqHoleGate,
    序空洞闸,
    错码_序空洞未搁,
    夹具目录,
    挂载空洞路由,
    载入夹具,
    注入跳号,
    种子连续,
    复测邻像禁串,
)

__all__ = [
    "序空洞闸",
    "SeqHoleGate",
    "错码_序空洞未搁",
    "ERROR_SEQ_HOLE_UNHELD",
    "注入跳号",
    "种子连续",
    "载入夹具",
    "夹具目录",
    "复测邻像禁串",
    "挂载空洞路由",
]
