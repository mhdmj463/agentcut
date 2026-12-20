"""E2 回归测试：素材理解与索引。

覆盖：
  · asr 文本清洗（去汉字间空格 + 繁简归一化）
  · 词→镜头时间分配
  · 端到端检索：关键词命中、语义命中（依赖 speech.mp4 已建库，无则跳过）

运行：python scripts/test_e2.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentcut.library import asr, embed, search  # noqa: E402


def check(name, cond):
    print(f"  {'✓' if cond else '✗'} {name}")
    if not cond:
        raise SystemExit(f"FAIL: {name}")


print("[1] 文本清洗")
check("去汉字间空格 + 繁转简", asr.normalize_text("歡 迎 收 看 本 期") == "欢迎收看本期")
check("繁转简", asr.to_simplified("虎門蕭煙") == "虎门萧烟")
check("空文本", asr.normalize_text("") == "" and asr.normalize_text(None) == "")

print("[2] 词→镜头分配")
words = [asr.Word("你好", 0.5, 1.0), asr.Word("世界", 1.5, 2.0),
         asr.Word("再见", 3.5, 4.0)]
shots = [(0.0, 2.5), (2.5, 5.0)]
out = asr.assign_to_shots(words, shots)
check("前两词落入镜头0", "你好" in out[0] and "世界" in out[0])
check("第三词落入镜头1", "再见" in out[1])
check("镜头0不含第三词", "再见" not in out[0])

print("[3] 端到端检索（依赖 speech.mp4 已建库）")
hits = search.search("虎门", n=5)
has_humen = any("虎门" in (h.transcript or "") for h in hits)
if hits:
    check("关键词 虎门 命中转写", has_humen)
else:
    # 素材库是本地数据（不入库），CI 上没有建过库，按文档「无则跳过」处理
    print("  · 跳过关键词校验（素材库为空，先跑 agentcut index <目录>）")

qvec = embed.embed_one("鸦片战争")
sem = search.search("鸦片战争", query_vec=qvec, n=5) if qvec is not None else []
# 「鸦片战争」不在转写里，靠语义应命中含「虎门」的镜头
sem_ok = any("虎门" in (h.transcript or "") for h in sem)
if sem:
    check("语义 鸦片战争 命中虎门镜头", sem_ok)
    check("语义结果带相似度分", all(h.score > 0 for h in sem))
else:
    print("  · 跳过语义校验（库中暂无嵌入向量，先跑 agentcut index 生成）")

print("\nE2 回归测试通过")
