"""标点恢复：CT-Transformer 中文标点模型（FunASR ONNX 量化版）。

whisper 的中文词级输出常常不带标点，断句只能靠停顿和长度兜底。
这里用 ModelScope 上的 punc_ct-transformer 给词流补标点，再把标点回填到
每个 Word 的末尾，词时间戳保持不变。

模型目录默认从 ModelScope 缓存读取，可用环境变量 AGENTCUT_PUNC_MODEL 指定。
模型缺失或推理失败时原样返回，不影响索引与剪辑主流程。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .asr import Word

PUNCT_CHARS = set("，。？！、；：,?!;:")
# 与模型 punc_list 对应：<unk> / 无标点 / 逗号 / 句号 / 问号 / 顿号
_PUNC_LABELS = ["", "", "，", "。", "？", "、"]
_MODEL_REL = Path("models") / "iic--punc_ct-transformer_zh-cn-common-vocab272727-onnx" / \
    "snapshots" / "master"

_session = None
_vocab: dict[str, int] | None = None
_warned = False


def model_dir() -> Path | None:
    """找到模型目录；找不到返回 None。"""
    env = os.environ.get("AGENTCUT_PUNC_MODEL")
    if env:
        p = Path(env).expanduser()
        return p if (p / "model_quant.onnx").exists() else None
    bases = [os.environ.get("MODELSCOPE_CACHE"), "~/.cache/modelscope"]
    for base in bases:
        if not base:
            continue
        p = Path(base).expanduser() / _MODEL_REL
        if (p / "model_quant.onnx").exists():
            return p
    return None


def available() -> bool:
    return model_dir() is not None


def _load():
    """懒加载 onnx 会话与字符表；失败返回 (None, None) 并只提示一次。"""
    global _session, _vocab, _warned
    if _session is not None or _warned:
        return _session, _vocab
    root = model_dir()
    if root is None:
        _warned = True
        return None, None
    try:
        import onnxruntime as ort

        tokens = json.loads((root / "tokens.json").read_text(encoding="utf-8"))
        _vocab = {t: i for i, t in enumerate(tokens)}
        _session = ort.InferenceSession(
            str(root / "model_quant.onnx"), providers=["CPUExecutionProvider"])
        return _session, _vocab
    except Exception as e:
        _warned = True
        print(f"[punct] 标点模型加载失败，跳过标点恢复：{e}", file=sys.stderr)
        return None, None


def _split_chunks(text: str, max_chars: int = 180) -> list[tuple[str, bool]]:
    """切块，返回 [(文本, 是否最后一块)]。

    优先退到最近的标点处断开，避免把句子从中间切断；
    长度兜底时只能硬切。块尾若不是整段结尾，restore 会丢弃该位置
    的标点——模型对任意输入末尾都倾向补句号，那不是真实语义。
    """
    chunks: list[tuple[str, bool]] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + max_chars, n)
        if end < n:
            floor = start + max_chars // 2
            for j in range(end, floor, -1):
                if text[j - 1] in "。！？；，、":
                    end = j
                    break
        chunks.append((text[start:end], end >= n))
        start = end
    return chunks


def restore(text: str, max_chars: int = 180) -> str:
    """给纯文本补标点。模型不可用时原样返回。"""
    if not text:
        return text
    sess, vocab = _load()
    if sess is None or vocab is None:
        return text
    import numpy as np

    out: list[str] = []
    for chunk, is_last in _split_chunks(text, max_chars):
        ids = [vocab.get(ch, 0) for ch in chunk]
        try:
            logits = sess.run(None, {
                "inputs": np.array([ids], dtype=np.int32),
                "text_lengths": np.array([len(ids)], dtype=np.int32),
            })[0][0]
        except Exception:
            out.append(chunk)
            continue
        for i, (ch, row) in enumerate(zip(chunk, logits)):
            if not is_last and i == len(chunk) - 1:
                out.append(ch)
                continue
            label = int(np.argmax(row))
            p = _PUNC_LABELS[label] if 0 <= label < len(_PUNC_LABELS) else ""
            out.append(ch + p)
    return "".join(out)


def punctuate_words(words: list[Word], log=None) -> list[Word]:
    """把标点回填到词尾，时间戳不变。

    模型只插入标点、不改字，因此可以用字符双指针对齐；
    一旦字符对不上（转写含模型改写的英文/数字），放弃回填、原样返回。
    """
    if not words:
        return words
    text = "".join(w.text for w in words)
    marked = restore(text)
    if marked == text:
        return words

    marks = [""] * len(text)
    pos = 0
    for ch in marked:
        if ch in PUNCT_CHARS:
            if pos > 0:
                marks[pos - 1] += ch
            continue
        if pos >= len(text) or text[pos] != ch:
            if log:
                log("    标点对齐失败，保留原始转写")
            return words
        pos += 1
    if pos != len(text):
        return words

    out: list[Word] = []
    cursor = 0
    for w in words:
        n = len(w.text)
        out.append(Word(w.text + "".join(marks[cursor:cursor + n]),
                        w.start, w.end))
        cursor += n
    return out
