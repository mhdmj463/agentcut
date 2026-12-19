"""素材库索引编排：扫描目录 → 探测 → 切分 → 入库。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import asr, corrections, db, embed, punct
from .probe import probe
from .shots import analyze


@dataclass
class IndexReport:
    scanned: int = 0
    indexed: int = 0
    skipped: int = 0
    failed: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.failed is None:
            self.failed = []


def scan_video_files(root: str | Path) -> list[str]:
    p = Path(root)
    if p.is_file():
        return [str(p.resolve())] if db.is_video(p) else []
    files: list[str] = []
    for p in p.rglob("*"):
        if p.is_file() and db.is_video(p):
            files.append(str(p.resolve()))
    return sorted(files)


def index_folder(root: str, home_dir: Path | None = None,
                 concat_bin: str | None = None,
                 threshold: float = 27.0, min_scene_len: int = 15,
                 reindex: bool = False, do_asr: bool = True,
                 asr_model: str = "base", asr_lang: str | None = None,
                 do_embed: bool = True,
                 log=print) -> IndexReport:
    if do_asr:
        asr.set_hf_mirror()
    home_p = db.home(home_dir)
    report = IndexReport()
    conn = db.connect(home_dir)
    try:
        for fpath in scan_video_files(root):
            report.scanned += 1
            existing = conn.execute(
                "SELECT id FROM media WHERE path = ?", (fpath,)
            ).fetchone()
            if existing and not reindex:
                report.skipped += 1
                log(f"  跳过（已索引）: {Path(fpath).name}")
                continue
            try:
                _index_one(conn, fpath, home_p, concat_bin, threshold, min_scene_len,
                           do_asr, asr_model, asr_lang, do_embed, log)
                report.indexed += 1
                log(f"  ✓ {Path(fpath).name}")
            except Exception as e:
                report.failed.append(f"{fpath}: {e}")
                log(f"  ✗ {Path(fpath).name}: {e}")
        conn.commit()
    finally:
        conn.close()
    return report


def _index_one(conn, fpath: str, home_p: Path, concat_bin: str | None,
               threshold: float, min_scene_len: int,
               do_asr: bool, asr_model: str, asr_lang: str | None,
               do_embed: bool, log) -> None:
    p = Path(fpath)
    info = probe(fpath, concat_bin)

    cur = conn.execute(
        "SELECT id FROM media WHERE path = ?", (fpath,)
    ).fetchone()
    if cur:
        media_id = cur["id"]
        conn.execute("DELETE FROM shots WHERE media_id = ?", (media_id,))
        conn.execute(
            "UPDATE media SET basename=?, duration=?, width=?, height=?, fps=?, "
            "fps_fraction=?, video_codec=?, has_audio=?, shot_count=0 WHERE id=?",
            (p.name, info.duration, info.width, info.height, info.fps,
             info.fps_fraction, info.video_codec, 1 if info.has_audio else 0, media_id),
        )
    else:
        cur = conn.execute(
            "INSERT INTO media (path, basename, duration, width, height, fps, "
            "fps_fraction, video_codec, has_audio) VALUES (?,?,?,?,?,?,?,?,?)",
            (fpath, p.name, info.duration, info.width, info.height, info.fps,
             info.fps_fraction, info.video_codec, 1 if info.has_audio else 0),
        )
        media_id = cur.lastrowid

    shots = analyze(fpath, home_p, threshold, min_scene_len)

    transcripts = [""] * len(shots)
    words: list[asr.Word] = []
    if do_asr and info.has_audio:
        log(f"    转写中（{asr_model}）…")
        words = asr.transcribe(fpath, model_size=asr_model, language=asr_lang)
        # 纠错必须早于标点：标点模型会把「月圆身心」插成「月，圆身心」，
        # 规则就再也匹配不上了
        if words:
            words, fixes = corrections.correct_words(
                words, corrections.load_rules(home_p), log=log)
            if fixes:
                uniq = list(dict.fromkeys(fixes))
                log(f"    纠正同音错字 {len(fixes)} 处：" +
                    "、".join(f"{a}→{b}" for a, b in uniq[:5]))
        if words and punct.available():
            log("    恢复标点…")
            words = punct.punctuate_words(words, log=log)
        elif words:
            log("    未找到标点模型，跳过标点恢复"
                "（iic/punc_ct-transformer_zh-cn-common-vocab272727-onnx）")
        transcripts = asr.assign_to_shots(
            words, [(s.t_in, s.t_out) for s in shots])

    conn.executemany(
        "INSERT INTO shots (media_id, idx, t_in, t_out, duration, keyframe_path, transcript) "
        "VALUES (?,?,?,?,?,?,?)",
        [(media_id, s.idx, s.t_in, s.t_out, s.duration, s.keyframe_rel,
          transcripts[s.idx] or None)
         for s in shots],
    )

    # 词级时间戳是 E3 断句 / 停顿 / 字幕的唯一依据，单独成表保存
    conn.execute("DELETE FROM words WHERE media_id = ?", (media_id,))
    if words:
        conn.executemany(
            "INSERT INTO words (media_id, idx, text, start, end) VALUES (?,?,?,?,?)",
            [(media_id, i, asr.normalize_text(w.text), w.start, w.end)
             for i, w in enumerate(words)],
        )
    conn.execute(
        "UPDATE media SET shot_count = ? WHERE id = ?", (len(shots), media_id)
    )

    if do_embed and shots:
        log(f"    生成嵌入…")
        embed.embed_shots_for_media(media_id, home_p, conn=conn)


def stats(home_dir: Path | None = None) -> dict:
    conn = db.connect(home_dir)
    try:
        m = conn.execute("SELECT COUNT(*) n, COALESCE(SUM(duration),0) dur FROM media").fetchone()
        s = conn.execute("SELECT COUNT(*) n FROM shots").fetchone()
        return {"media": m["n"], "shots": s["n"],
                "media_seconds": round(m["dur"], 2)}
    finally:
        conn.close()
