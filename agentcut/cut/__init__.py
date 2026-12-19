"""E3 粗剪决策层：断句 → cut list → 粗剪 IR。

与 library 的分工：
  library 只负责「素材是什么」（转写、镜头、检索）；
  cut 负责「这条口播该怎么剪」（结构、删减、字幕、装配）。

本层不直接调用 Concat，输出仍是 IR，交给 executor 构建，
这样粗剪与精修共用同一套可校验链路。
"""

from . import detect, planner, segment  # noqa: F401
