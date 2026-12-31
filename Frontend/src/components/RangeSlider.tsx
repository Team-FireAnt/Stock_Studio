import type { CSSProperties } from "react";

/** 손잡이가 둘인 범위 고르기. 값은 `steps`의 자리로 다룬다. */
export function RangeSlider({ min, max, value, onChange, labels }: {
  min: number; max: number; value: [number, number]; onChange: (value: [number, number]) => void; labels: [string, string];
}) {
  const [low, high] = value;
  const size = max - min;
  const style = { "--from": `${((low - min) / size) * 100}%`, "--to": `${((high - min) / size) * 100}%` } as CSSProperties;
  return (
    <div className="range-slider" style={style}>
      <input type="range" min={min} max={max} value={low} aria-label={labels[0]} style={{ zIndex: low > (min + max) / 2 ? 2 : 1 }} onChange={(event) => onChange([Math.min(Number(event.target.value), high), high])} />
      <input type="range" min={min} max={max} value={high} aria-label={labels[1]} onChange={(event) => onChange([low, Math.max(Number(event.target.value), low)])} />
    </div>
  );
}
