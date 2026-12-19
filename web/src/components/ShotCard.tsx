import { api } from "../api";
import type { ShotHit } from "../types";

export function ShotCard({
  shot,
  onOpen,
  onUse,
}: {
  shot: ShotHit;
  onOpen: (shot: ShotHit) => void;
  onUse?: (shot: ShotHit) => void;
}) {
  return (
    <article className="shot-card">
      <button className="shot-thumb" onClick={() => onOpen(shot)}>
        {shot.keyframe ? (
          <img src={api.keyframeUrl(shot.keyframe)} alt={shot.basename} loading="lazy" />
        ) : (
          <span className="thumb-empty">无关键帧</span>
        )}
        <span className="thumb-duration">{shot.duration.toFixed(1)}s</span>
      </button>
      <div className="shot-body">
        <div className="shot-name" title={shot.basename}>
          {shot.basename}
        </div>
        <div className="muted small mono">
          {shot.tIn.toFixed(2)} – {shot.tOut.toFixed(2)}
        </div>
        {shot.transcript && <p className="shot-text">{shot.transcript}</p>}
        <div className="shot-foot">
          <span className="pill muted">相关度 {shot.score.toFixed(2)}</span>
          {shot.shotSize && <span className="pill muted">{shot.shotSize}</span>}
          {onUse && (
            <button className="btn ghost small" onClick={() => onUse(shot)}>
              预览
            </button>
          )}
        </div>
      </div>
    </article>
  );
}
