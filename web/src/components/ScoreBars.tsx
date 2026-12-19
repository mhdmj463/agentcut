const ORDER = [
  ["semantic", "语义"],
  ["visual", "视觉"],
  ["duration", "时长"],
  ["shotSize", "景别"],
  ["quality", "画质"],
  ["diversity", "多样"],
  ["aspect", "画幅"],
  ["license", "授权"],
] as const;

export function ScoreBars({ parts }: { parts: Record<string, number> }) {
  return (
    <div className="score-bars">
      {ORDER.map(([key, label]) => {
        const value = parts[key] ?? 0;
        return (
          <div className="score-row" key={key}>
            <span>{label}</span>
            <div className="score-track">
              <div className="score-fill" style={{ width: `${Math.round(value * 100)}%` }} />
            </div>
            <span className="mono">{value.toFixed(2)}</span>
          </div>
        );
      })}
    </div>
  );
}
