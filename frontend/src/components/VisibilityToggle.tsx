import { useRef } from "react";
import type { CanonVisibility } from "../api/types";

export function VisibilityToggle({ value, onChange, label, disabled = false, saving = false }: {
  value: CanonVisibility;
  onChange: (value: CanonVisibility) => void;
  label: string;
  disabled?: boolean;
  saving?: boolean;
}) {
  const shared = value === "shared";
  const startX = useRef<number | null>(null);
  const swiped = useRef(false);
  return (
    <div className="visibility-control">
      <button
        type="button"
        role="switch"
        aria-label={label}
        aria-checked={shared}
        aria-busy={saving}
        disabled={disabled}
        className="visibility-toggle"
        onPointerDown={(event) => {
          startX.current = event.clientX;
          swiped.current = false;
          event.currentTarget.setPointerCapture?.(event.pointerId);
        }}
        onPointerCancel={() => { startX.current = null; swiped.current = false; }}
        onPointerUp={(event) => {
          if (startX.current === null || disabled) return;
          const distance = event.clientX - startX.current;
          startX.current = null;
          if (Math.abs(distance) >= 20) {
            swiped.current = true;
            const next = distance > 0 ? "shared" : "private";
            if (next !== value) onChange(next);
          }
        }}
        onClick={(event) => {
          if (swiped.current && event.detail !== 0) { swiped.current = false; return; }
          onChange(shared ? "private" : "shared");
        }}
      >
        <span className="visibility-track" aria-hidden="true"><span className="visibility-thumb" /></span>
        <span className="visibility-copy">
          <strong>{shared ? "Shared with players" : "Private"}</strong>
          <span>{shared ? "Visible to your campaign" : "Owner only"}</span>
        </span>
      </button>
      {saving && <span className="visibility-saving" role="status">Saving…</span>}
    </div>
  );
}
