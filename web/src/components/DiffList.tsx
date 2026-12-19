import type { DiffChange } from "../types";

const KIND_LABEL: Record<string, string> = {
  replace: "换素材",
  trim: "调入出点",
  speed: "变速",
  add: "新增",
  remove: "移除",
};

export function DiffList({
  changes,
  decisions,
  onToggle,
}: {
  changes: DiffChange[];
  decisions: Record<number, "accept" | "reject">;
  onToggle: (id: number, decision: "accept" | "reject") => void;
}) {
  if (!changes.length) {
    return <div className="empty-inline">两份 IR 没有内容改动</div>;
  }
  return (
    <div className="diff-list">
      {changes.map((c) => {
        const decision = decisions[c.id] || c.decision || "accept";
        return (
          <div className={`diff-item ${decision}`} key={c.id}>
            <div className="diff-head">
              <span className={`pill kind-${c.kind}`}>{KIND_LABEL[c.kind] || c.kind}</span>
              <span className="muted small">
                {c.unitId != null ? `单元 ${c.unitId}` : "无单元"}
              </span>
              <div className="seg">
                <button
                  className={decision === "accept" ? "on" : ""}
                  onClick={() => onToggle(c.id, "accept")}
                >
                  接受
                </button>
                <button
                  className={decision === "reject" ? "on reject" : ""}
                  onClick={() => onToggle(c.id, "reject")}
                >
                  拒绝
                </button>
              </div>
            </div>
            <div className="diff-text">{c.text || "（未记录台词来源）"}</div>
            <div className="diff-reason">{c.reason}</div>
            <div className="diff-sides">
              <div>
                <span className="muted small">之前</span>
                <code>{side(c.before)}</code>
              </div>
              <div>
                <span className="muted small">之后</span>
                <code>{side(c.after)}</code>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function side(v: any): string {
  if (!v) return "—";
  const name = v.basename || v.media || "";
  return `${name} [${v.srcIn ?? "?"}..${v.srcOut ?? "?"}]`;
}
