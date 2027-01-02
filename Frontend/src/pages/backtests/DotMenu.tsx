import { useEffect, useRef } from "react";
import type { TradeDot } from "@/chart/model";
import type { ChartScene } from "@/chart/ChartView";
import { momentLabel } from "@/lib/clock";
import { number, won } from "@/lib/format";
import { nameOf } from "@/lib/stocks";
import { useStore } from "@/lib/store";
import { fillOfDot, type Fill } from "./curve";

export interface DotSpot { dots: TradeDot[]; x: number; y: number }

/** 겹친 점을 펼쳐서 하나를 고른다(FE-BT-08). */
export function DotMenu({ spot, fills, onPick, onClose }: { spot: DotSpot; /** 점을 만들 때 쓴 체결. */ fills: Fill[]; onPick: (dot: TradeDot) => void; onClose: () => void }) {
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
          <i className={dot.side} /> <span>{dot.title}<small>{momentLabel(fills[fillOfDot(dot.id)]?.filled_t ?? dot.t)}</small></span>
        </button>
      ))}
    </div>
  );
}

/** 사고판 점에 마우스를 올렸을 때 그 체결을 보여 준다(FE-BT-08). `fills`는 점을 만들 때 쓴 것과 같아야 한다. */
export function FillTip({ scene, fills }: { scene: ChartScene; fills: Fill[] }) {
  const hover = useStore(scene.hover);
  if (!hover || hover.x === null || hover.dots.length === 0) return null;
  const { x, dots } = hover;
  return (
    <div className="curve-tip fill-tip" style={x > 260 ? { left: x - 22, transform: "translateX(-100%)" } : { left: x + 22 }}>
      {dots.slice(0, 5).map((dot) => {
        const fill = fills[fillOfDot(dot.id)];
        if (!fill) return null;
        return (
          <span key={dot.id} className="tip-trade">
            <i className={dot.side} />
            <span>
              <b>{nameOf(fill.code)} {won(fill.price)} {number(fill.shares)}주 {dot.side === "buy" ? "매수" : "매도"}</b>
              <time className="muted">{momentLabel(fill.filled_t)}</time>
            </span>
          </span>
        );
      })}
      {dots.length > 5 && <span className="muted">외 {dots.length - 5}건</span>}
    </div>
  );
}
