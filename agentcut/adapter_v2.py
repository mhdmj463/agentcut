"""Concat 适配层的 v2 扩展（混入类，不改 Adapter 基类）。

用法：与现有 Adapter 组合使用，例如

    class V2StdioAdapter(V2AdapterMixin, StdioAdapter):
        pass

本模块只负责「把 IR v2 字段翻译成 Concat 工具调用」，时间单位与参数
命名遵循 `concat-api-reference.md`：路径是工程文件夹、时间是秒、
关键帧位置是 0–1 比例。
"""

from __future__ import annotations

from typing import Any


class V2AdapterMixin:
    """提供 transform / 关键帧 / 蒙版 / 防抖 / clip_update / edit_apply。

    子类必须自己实现 `call(tool, args)`（例如与 StdioAdapter 组合）。
    """

    def clip_update(self, folder: str, clip_id: str,
                    patch: dict[str, Any]) -> dict[str, Any]:
        """按 ClipPatch 局部更新：opacity/volume/fadeIn/fadeOut/transitionIn 等。"""
        return self.call("clip_update", {
            "path": folder, "clipId": clip_id, "patch": patch,
        })

    def clip_transform(self, folder: str, clip_id: str,
                       **opts: Any) -> dict[str, Any]:
        """画面位置/缩放/旋转/拉伸。只传改动项，字段见 Concat clip_transform。"""
        args: dict[str, Any] = {"path": folder, "clipId": clip_id}
        args.update(opts)
        return self.call("clip_transform", args)

    def keyframe_set(self, folder: str, clip_id: str, prop: str,
                     at: float, value: float,
                     ease: list[float] | None = None) -> dict[str, Any]:
        """给片段属性落键（scale/offsetX/offsetY/rotation/stretchX/stretchY/
        opacity/volume），at 为 0–1 比例。"""
        args: dict[str, Any] = {
            "path": folder, "clipId": clip_id, "property": prop,
            "at": at, "value": value,
        }
        if ease is not None:
            args["ease"] = ease
        return self.call("keyframe_set", args)

    def clip_masks(self, folder: str, clip_id: str,
                   masks: list[dict[str, Any]] | None) -> dict[str, Any]:
        """整体替换蒙版列表；空数组或 None 表示全部移除。"""
        return self.call("clip_masks", {
            "path": folder, "clipId": clip_id, "masks": masks,
        })

    def clip_stabilize(self, folder: str, clip_id: str,
                       stabilize: dict[str, Any] | None) -> dict[str, Any]:
        """防抖开关与参数；None 表示关闭。"""
        return self.call("clip_stabilize", {
            "path": folder, "clipId": clip_id, "stabilize": stabilize,
        })

    def edit_apply(self, folder: str, command: dict[str, Any]) -> dict[str, Any]:
        """万能命令通道。转场/速度曲线/音画分离走这里。"""
        return self.call("edit_apply", {"path": folder, "command": command})

    def set_clip_speed_curve(self, folder: str, clip_id: str,
                             curve: list[dict[str, Any]],
                             ripple: bool = False) -> dict[str, Any]:
        """变速曲线。curve 每项 {at(0–1), speed, slope?}。"""
        return self.edit_apply(folder, {
            "op": "setClipSpeedCurve",
            "clipId": clip_id,
            "curve": curve,
            "ripple": ripple,
        })

    def set_track_flag(self, folder: str, track_id: str, flag: str,
                       value: bool) -> dict[str, Any]:
        """轨道开关：flag ∈ visible | muted。"""
        return self.edit_apply(folder, {
            "op": "setTrackFlag",
            "trackId": track_id,
            "flag": flag,
            "value": value,
        })

    def freeze_frame(self, folder: str, clip_id: str, time: float,
                     duration: float,
                     still: dict[str, Any] | None = None) -> dict[str, Any]:
        """在 time 秒处插入冻结帧：切开片段并插入时长 duration 的静帧，
        同轨后续片段整体后移。still 为探测过的静帧素材，None 时由 Concat 截帧。"""
        command: dict[str, Any] = {
            "op": "freezeFrame",
            "clipId": clip_id,
            "time": time,
            "duration": duration,
        }
        if still is not None:
            command["still"] = still
        return self.edit_apply(folder, command)

    def title_style_words(self, folder: str, clip_id: str, start: int,
                          end: int, patch: dict[str, Any]) -> dict[str, Any]:
        """给标题的字符区间 [start, end) 覆盖样式（颜色/字重/斜体等）。"""
        return self.call("title_style_words", {
            "path": folder, "clipId": clip_id,
            "start": start, "end": end, "patch": patch,
        })

    def effects_list(self, kind: str | None = None) -> list[dict[str, Any]]:
        """效果目录。kind ∈ effect | filter | audio | transition | generator。"""
        args: dict[str, Any] = {} if kind is None else {"kind": kind}
        result = self.call("effects_list", args)
        if isinstance(result, dict) and isinstance(result.get("data"), list):
            return result["data"]
        return result if isinstance(result, list) else []

    def effect_layer_add(self, folder: str, start: float, effect_id: str,
                         name: str, duration: float | None = None,
                         track_id: str | None = None) -> dict[str, Any]:
        """加效果图层，作用于其下所有内容。返回摘要（含 createdId）。"""
        args: dict[str, Any] = {
            "path": folder, "start": start,
            "effectId": effect_id, "name": name,
        }
        if duration is not None:
            args["duration"] = duration
        if track_id is not None:
            args["trackId"] = track_id
        return self.call("effect_layer_add", args)

    def effect_key_set(self, folder: str, clip_id: str, entry: int, key: str,
                       at: float, value: float,
                       ease: list[float] | None = None) -> dict[str, Any]:
        """给特效链第 entry 个效果的 key 参数落键。"""
        args: dict[str, Any] = {
            "path": folder, "clipId": clip_id, "entry": entry,
            "key": key, "at": at, "value": value,
        }
        if ease is not None:
            args["ease"] = ease
        return self.call("effect_key_set", args)


__all__ = ["V2AdapterMixin"]
