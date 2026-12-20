"""E4-3 修正回归：景别主体判定与参考 profile 置信度。

    python scripts/test_e4_shot_size.py

背景：旧实现只看 Haar 人脸面积占比，无脸素材（游戏/空镜/产品）一律判
「全景」，40/40 退化；参考 profile 的置信度又把「不适用的字段」当成低置信
（无台词 script=0.2、未实现的 styleEmbedding=0.0），把 lowConfidenceRatio
无谓抬到 0.667，卡住发布门槛。

覆盖：
  1. 景别分档阈值（主体占画框高度）；
  2. 无人脸时显著性回退：大主体判近景/特写，小主体判全景；
  3. 无主体画面回退为全景，且记录来源 fallback；
  4. confidence_for 只给适用字段，不适用字段不出现；
  5. 本套素材的低置信度占比为 0（门槛 ≤0.2）；
  6. 老库迁移补齐 shot_size_src / subject_ratio。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentcut.eval.reference import low_confidence_ratio  # noqa: E402
from agentcut.library import cards, db  # noqa: E402
from agentcut.reference.analyze import confidence_for  # noqa: E402


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}" + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        raise SystemExit(1)


def frame_with_blob(size: int, blob: float, bg: int = 20,
                    fg: int = 230) -> np.ndarray:
    """size×size 深色背景 + 居中亮块，blob 为亮块高度占比。"""
    img = np.full((size, size, 3), bg, dtype=np.uint8)
    side = max(4, int(size * blob))
    top = (size - side) // 2
    img[top:top + side, top:top + side] = fg
    return img


def test_bands() -> None:
    print("\n[1] 景别分档")
    cases = [(0.80, "特写"), (0.70, "特写"), (0.60, "近景"),
             (0.45, "近景"), (0.30, "中景"), (0.20, "中景"),
             (0.10, "全景"), (0.0, "全景")]
    for ratio, expect in cases:
        got = cards._shot_size(ratio)
        check(f"高度 {ratio:.2f} → {expect}", got == expect, got)


def test_saliency_fallback() -> None:
    print("\n[2] 无人脸时的显著性回退")
    big = cards.analyze_frame(frame_with_blob(480, 0.75))
    check("大主体不是全景", big["shot_size"] != "全景",
          f"{big['shot_size']} src={big['shot_size_src']}")
    check("大主体来源为 saliency 或 face",
          big["shot_size_src"] in ("saliency", "face"), big["shot_size_src"])
    check("大主体高度占比 > 0.45", big["subject_ratio"] > 0.45,
          str(big["subject_ratio"]))

    small = cards.analyze_frame(frame_with_blob(480, 0.08))
    check("小主体判全景", small["shot_size"] == "全景",
          f"{small['shot_size']} src={small['shot_size_src']}")

    flat = cards.analyze_frame(np.full((480, 480, 3), 90, dtype=np.uint8))
    check("无主体回退 fallback", flat["shot_size_src"] == "fallback",
          flat["shot_size_src"])
    check("无主体判全景", flat["shot_size"] == "全景", flat["shot_size"])

    check("返回 face_ratio 字段", "face_ratio" in big)
    check("返回 subject_ratio 字段", "subject_ratio" in big)


def test_confidence() -> None:
    print("\n[3] 参考 profile 置信度")
    conf = confidence_for(shots=24, words=0, has_audio=True,
                          loudness=-18.0, palette=True)
    check("无台词不写 script", "script" not in conf, str(conf))
    check("未实现字段不出现", "styleEmbedding" not in conf, str(conf))
    check("适用字段都 ≥0.5", all(v >= 0.5 for v in conf.values()), str(conf))
    check("低置信度占比为 0", low_confidence_ratio(conf) == 0.0,
          str(low_confidence_ratio(conf)))

    conf2 = confidence_for(shots=2, words=0, has_audio=False,
                           loudness=None, palette=False)
    check("无调色板时 visual 低置信", conf2["visual"] < 0.5, str(conf2))
    check("无音轨不写 audio", "audio" not in conf2, str(conf2))
    check("存在低置信字段时占比 >0.2",
          (low_confidence_ratio(conf2) or 0) > 0.2,
          str(low_confidence_ratio(conf2)))


def test_migration() -> None:
    print("\n[4] 老库迁移")
    with tempfile.TemporaryDirectory(prefix="agentcut-e43-") as tmp:
        home = Path(tmp)
        import sqlite3
        conn = sqlite3.connect(str(home / "library.db"))
        conn.execute(
            "CREATE TABLE shots (id INTEGER PRIMARY KEY, media_id INTEGER, "
            "idx INTEGER, t_in REAL, t_out REAL, duration REAL, "
            "keyframe_path TEXT, transcript TEXT, embedding BLOB, "
            "scene_score REAL, shot_size TEXT, face_ratio REAL)")
        conn.execute(
            "CREATE TABLE media (id INTEGER PRIMARY KEY, path TEXT UNIQUE, "
            "basename TEXT)")
        conn.commit()
        conn.close()
        conn = db.connect(home)
        try:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(shots)")}
        finally:
            conn.close()
        check("shot_size_src 已补齐", "shot_size_src" in cols, str(sorted(cols)))
        check("subject_ratio 已补齐", "subject_ratio" in cols, str(sorted(cols)))


def main() -> None:
    test_bands()
    test_saliency_fallback()
    test_confidence()
    test_migration()
    print("\n全部通过。")


if __name__ == "__main__":
    main()
