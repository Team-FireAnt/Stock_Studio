import { useEffect, useRef } from "react";
import type { TradeDot } from "@/chart/model";
import { momentLabel } from "@/lib/clock";

export interface DotSpot { dots: TradeDot[]; x: number; y: number }

/** 겹친 점을 펼쳐서 하나를 고른다(FE-BT-08). */
export function DotMenu({ spot, onPick, onClose }: { spot: DotSpot; onPick: (dot: TradeDot) => void; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.querySelector("button")?.focus();
    const away = (event: PointerEvent) => !box.current?.contains(event.target as Node) && onClose();
    const key = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("pointerdown", away, true);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("pointerdown", away, true);
      window.removeEventListener("keydown", key);
    };
  }, [onClose]);
  return (
    <div ref={box} className="dot-menu" role="menu" aria-label="겹친 거래" style={{ left: `min(${Math.max(4, spot.x - 20)}px, calc(100% - 250px))`, top: spot.y + 12 }}>
      {spot.dots.map((dot) => (
        <button key={dot.id} type="button" role="menuitem" className="menu-item" onClick={() => { onPick(dot); onClose(); }}>
          <i className={dot.side} /> <span>{dot.title}<small>{momentLabel(dot.t)}</small></span>
        </button>
      ))}
    </div>
  );
}
