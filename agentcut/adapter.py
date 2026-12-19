"""Concat MCP 适配层。

职责：把 Concat 的 46 个工具收敛成一组稳定、可测试的方法。
业务代码（IR、执行器、CLI）只依赖 Adapter 基类，从不直接调工具名，
将来从 R1（复用 Concat）切到 R2/R3（fork/自研）只换一个子类。

约束（来自 Concat 实测）：
  · path 参数一律是**工程文件夹**，不是文件
  · 时间参数是**秒**（float），关键帧位置才是 0–1 比例
  · 所有编辑先落内存，project_save 才写盘；导出前必须 save
  · 被拒绝的编辑返回纯文本说明（code: failed），不是 JSON
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any


class ConcatError(RuntimeError):
    """Concat 拒绝了一次操作。消息即窗口给出的原文说明。"""


class Adapter:
    """所有高层剪辑方法的基类。子类只需要实现 transport。"""

    # ---------------------------------------------------------------- transport

    def call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def list_tools(self) -> list[str]:
        raise NotImplementedError

    def __enter__(self) -> "Adapter":
        return self

    def __exit__(self, *exc: Any) -> None:
        pass

    # ---------------------------------------------------------------- 工程

    def open_if_needed(self, folder: str) -> None:
        """新 session 里工程默认是关闭的，任何读/写前都要先 open。
        这里记住已打开的工程，避免每次调用都重复 open。"""
        opened = self._opened
        key = folder.replace("\\", "/").lower()
        if key not in opened:
            self.call("project_open", {"path": folder})
            opened.add(key)

    @property
    def _opened(self) -> set[str]:
        s = getattr(self, "_opened_set", None)
        if s is None:
            s = set()
            self._opened_set = s
        return s

    def create_project(self, location: str, name: str,
                       fps: int = 30, width: int = 1920, height: int = 1080,
                       color_space: str = "sdr") -> str:
        """建工程并返回工程文件夹路径。已存在则抛 ConcatError。"""
        self.call("project_create", {
            "location": location,
            "name": name,
            "video": {
                "width": width, "height": height,
                "rateNum": fps, "rateDen": 1, "colorSpace": color_space,
            },
        })
        folder = str(Path(location) / name).replace("\\", "/")
        self._opened.add(folder.lower())
        return folder

    def open_project(self, folder: str) -> dict[str, Any]:
        r = self.call("project_open", {"path": folder})
        self._opened.add(folder.replace("\\", "/").lower())
        return r

    def save(self, folder: str) -> None:
        self.open_if_needed(folder)
        self.call("project_save", {"path": folder})

    def read(self, folder: str) -> dict[str, Any]:
        """读取当前时间线摘要（track / clip / media 的 id 都从这里拿）。"""
        self.open_if_needed(folder)
        return self.call("timeline_read", {"path": folder})

    # ---------------------------------------------------------------- 素材

    def probe(self, file: str) -> dict[str, Any]:
        """探测文件，不动工程。path 在这里指的是**文件**。"""
        return self.call("media_probe", {"path": file})

    def import_media(self, folder: str, file: str) -> str:
        """导入素材箱，返回 m_xxx。"""
        r = self.call("media_import", {"path": folder, "file": file})
        return r["createdId"]

    # ---------------------------------------------------------------- 轨道与片段

    def add_track(self, folder: str, bottom: bool = True) -> str:
        """加一条轨道，返回 t_xxx。bottom=True 加在最底层，
        因此按 IR 顺序依次加入时，index 0 最终位于最上层。"""
        return self.call("track_add", {"path": folder, "bottom": bottom})["createdId"]

    def clip_add(self, folder: str, media_id: str, track_id: str,
                 start_sec: float, ripple: bool = False) -> str:
        """把素材整段放到时间线 start_sec，返回 c_xxx。"""
        r = self.call("clip_add", {
            "path": folder, "mediaId": media_id, "trackId": track_id,
            "start": start_sec, "ripple": ripple,
        })
        return r["createdId"]

    def clip_trim(self, folder: str, clip_id: str, edge: str,
                  delta_sec: float, ripple: bool = False) -> dict[str, Any]:
        """拖片段一端。edge=start：正数右移（缩短）；edge=end：正数右移（加长）。"""
        return self.call("clip_trim", {
            "path": folder, "clipId": clip_id,
            "edge": edge, "delta": delta_sec, "ripple": ripple,
        })

    def clip_speed(self, folder: str, clip_id: str, speed: float,
                   ripple: bool = False) -> dict[str, Any]:
        return self.call("clip_speed", {
            "path": folder, "clipId": clip_id,
            "speed": speed, "ripple": ripple,
        })

    def move_clip(self, folder: str, clip_id: str, track_id: str,
                  start_sec: float) -> dict[str, Any]:
        """把片段移到指定轨道的 start_sec。裁头后必须调它把位置拨回去。"""
        return self.call("clips_move", {
            "path": folder,
            "moves": [{"clipId": clip_id, "start": start_sec, "trackId": track_id}],
        })

    def clips_remove(self, folder: str, clip_ids: list[str],
                     ripple: bool = False) -> dict[str, Any]:
        return self.call("clips_remove", {
            "path": folder, "clipIds": clip_ids, "ripple": ripple,
        })

    # ---------------------------------------------------------------- 文字

    def title_add(self, folder: str, text: str, start_sec: float,
                  duration_sec: float, offset_y: float = 0.35,
                  style: dict[str, Any] | None = None) -> str:
        base = {
            "fontFamily": "Hanken Grotesk", "fontSize": 0.09, "fontWeight": 700,
            "color": "#ffffff", "align": "center",
            "strokeWidth": 0.02, "strokeColor": "#000000",
        }
        if style:
            base.update(style)
        base["content"] = text
        r = self.call("title_add", {
            "path": folder, "start": start_sec, "duration": duration_sec,
            "offsetY": offset_y, "style": base,
        })
        return r["createdId"]

    def captions_add(self, folder: str, captions: list[dict[str, Any]],
                     style: dict[str, Any] | None = None,
                     offset_y: float = 0.35) -> dict[str, Any]:
        """captions 每项 {start, end, text}，单位秒。"""
        return self.call("captions_add", {
            "path": folder, "captions": captions,
            "style": style, "offsetY": offset_y,
        })

    # ---------------------------------------------------------------- 导出

    def preview(self, folder: str, time_sec: float, output: str | None = None,
                width: int | None = None, height: int | None = None) -> Any:
        """取某一时刻的合成帧。给了 output 就写 PNG 文件。"""
        self.open_if_needed(folder)
        args: dict[str, Any] = {"path": folder, "time": time_sec}
        if output:
            args["output"] = output
        if width and height:
            args["width"] = width
            args["height"] = height
        return self.call("preview_frame", args)

    def export(self, folder: str, output: str,
               width: int = 1920, height: int = 1080,
               fps: int = 30, codec: str = "h264",
               save_before: bool = True,
               crf: int | None = None,
               preset: str | None = None,
               hdr: bool | None = None,
               ten_bit: bool | None = None,
               color_range: str | None = None,
               progress: Any = None) -> str:
        self.open_if_needed(folder)
        if save_before:
            self.save(folder)
        args: dict[str, Any] = {
            "path": folder, "output": output,
            "width": width, "height": height,
            "rateNum": fps, "rateDen": 1, "codec": codec,
        }
        if crf is not None:
            args["crf"] = int(crf)
        if preset is not None:
            args["preset"] = preset
        if hdr is not None:
            args["hdr"] = bool(hdr)
        if ten_bit is not None:
            args["tenBit"] = bool(ten_bit)
        if color_range is not None:
            args["colorRange"] = color_range
        job = self.call("export_start", args)["job"]
        while True:
            st = self.call("export_status", {"job": job})
            if progress is not None:
                progress(st)
            state = st.get("state")
            if state in ("done", "failed", "cancelled"):
                if state == "failed":
                    raise ConcatError(f"导出失败：{st.get('error')}")
                return st.get("file") or output
            time.sleep(0.3)

    # ---------------------------------------------------------------- 工具

    @staticmethod
    def find_clip(summary: dict[str, Any], clip_id: str) -> dict[str, Any] | None:
        for c in summary.get("timeline", {}).get("clips", []):
            if c.get("id") == clip_id:
                return c
        return None

    @staticmethod
    def clips_of_track(summary: dict[str, Any], track_id: str) -> list[dict[str, Any]]:
        return [c for c in summary.get("timeline", {}).get("clips", [])
                if c.get("track") == track_id]


# --------------------------------------------------------------------------
# stdio transport：直接拉起 concat --mcp headless
# --------------------------------------------------------------------------

class StdioAdapter(Adapter):
    """整条生命周期共享同一个事件循环与同一个 MCP session。

    必须用 with 语句：

        with StdioAdapter(r"C:\\Programs\\Concat\\concat.exe") as a:
            a.read(folder)
    """

    def __init__(self, concat_bin: str, ui_mode: str = "headless"):
        self.concat_bin = concat_bin
        self.ui_mode = ui_mode
        self._loop: asyncio.AbstractEventLoop | None = None
        self._session = None
        self._stdio_cm = None

    def __enter__(self) -> "StdioAdapter":
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._open())
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._loop is None:
            return
        try:
            self._loop.run_until_complete(self._close())
        finally:
            self._loop.close()
            asyncio.set_event_loop(None)
            self._loop = None

    async def _open(self) -> None:
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as e:  # pragma: no cover
            raise ImportError("需要 MCP Python SDK：pip install mcp") from e

        server = StdioServerParameters(
            command=self.concat_bin, args=["--mcp", self.ui_mode],
        )
        self._stdio_cm = stdio_client(server)
        read, write = await self._stdio_cm.__aenter__()
        self._session = ClientSession(read, write)
        await self._session.__aenter__()
        await self._session.initialize()

    async def _close(self) -> None:
        if self._session is not None:
            try:
                await self._session.__aexit__(None, None, None)
            except Exception:
                pass
            self._session = None
        if self._stdio_cm is not None:
            try:
                await self._stdio_cm.__aexit__(None, None, None)
            except Exception:
                pass
            self._stdio_cm = None

    def call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        if self._session is None:
            raise RuntimeError("Adapter 未打开，请使用 with StdioAdapter(...) as a:")
        result = self._loop.run_until_complete(
            self._session.call_tool(tool, arguments=args)
        )
        return self._parse(tool, result)

    def list_tools(self) -> list[str]:
        if self._session is None:
            raise RuntimeError("Adapter 未打开")
        result = self._loop.run_until_complete(self._session.list_tools())
        return [t.name for t in result.tools]

    @staticmethod
    def _parse(tool: str, result: Any) -> dict[str, Any]:
        texts = [c.text for c in result.content
                 if getattr(c, "type", None) == "text" and getattr(c, "text", None)]
        raw = texts[0] if texts else ""
        if raw and raw.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else {"data": parsed}
            except json.JSONDecodeError:
                pass
        # 纯文本 = 拒绝或错误说明
        raise ConcatError(f"{tool}: {raw.strip() or '空响应'}")
