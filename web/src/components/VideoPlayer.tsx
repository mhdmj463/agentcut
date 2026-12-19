import { useEffect, useRef } from "react";

export function VideoPlayer({
  src,
  poster,
  label,
  emptyHint = "还没有可预览的成片",
  seekTo,
  onTime,
}: {
  src: string | null;
  poster?: string;
  label?: string;
  emptyHint?: string;
  seekTo?: number;
  onTime?: (time: number) => void;
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || typeof seekTo !== "number" || !Number.isFinite(seekTo)) return;
    if (Math.abs(video.currentTime - seekTo) > 0.25) {
      video.currentTime = Math.max(0, seekTo);
    }
  }, [seekTo, src]);

  if (!src) {
    return (
      <div className="player empty">
        <span>{emptyHint}</span>
      </div>
    );
  }
  return (
    <div className="player">
      {label && <div className="player-label">{label}</div>}
      <video
        ref={videoRef}
        key={src}
        src={src}
        poster={poster}
        controls
        preload="metadata"
        onTimeUpdate={(event) => onTime?.(event.currentTarget.currentTime)}
      />
    </div>
  );
}
