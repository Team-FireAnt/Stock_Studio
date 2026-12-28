import { useEffect, useRef, type RefObject } from 'react';
import { direction, num, pct, share, signedWon, won } from '../format';
import { cx } from './cx';

const CLASS = { '1': 'up', '-1': 'down', '0': 'flat' } as const;

/** 오름, 내림, 그대로의 글자색 클래스. 색만으로는 뜻이 안 통하니 부호가 있는 글자에 붙인다 */
export const dirClass = (v: number | null | undefined) => CLASS[direction(v)];

const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

/**
 * 값이 바뀌면 그 요소의 바탕을 오름·내림 색으로 잠깐 물들인다. 가격 칸 전체를 물들일 때 쓴다.
 *
 *   const cell = useFlash<HTMLTableCellElement>(row.price);
 *   <td ref={cell}>
 */
export function useFlash<T extends HTMLElement>(value: number | null | undefined): RefObject<T | null> {
  const ref = useRef<T>(null);
  const before = useRef(value);
  useEffect(() => {
    const was = before.current;
    before.current = value;
    if (was == null || value == null || was === value || calm()) return;
    const colour = value > was ? 'var(--up-soft)' : 'var(--down-soft)';
    ref.current?.animate({ backgroundColor: [colour, 'transparent'] }, { duration: 500, easing: 'ease-out' });
  }, [value]);
  return ref;
}

export interface PriceProps {
  value: number | null | undefined;
  /** 색을 정하는 값. 보통 전일 대비 등락률이다. 비우면 글자색 그대로 */
  by?: number | null;
  /** 뒤에 "원"을 붙인다 */
  unit?: boolean;
  /** 실시간으로 바뀌는 자리면 켠다. 바뀔 때 바탕이 잠깐 물든다 */
  flash?: boolean;
  className?: string;
}

/** 가격 하나. 크기와 굵기는 부르는 쪽이 정한다 */
export function Price({ value, by, unit, flash, className }: PriceProps) {
  const ref = useFlash<HTMLSpanElement>(flash ? value : null);
  return (
    <span
      ref={ref} className={cx(by !== undefined && dirClass(by), className)}
      style={flash ? { borderRadius: 4 } : undefined}
    >
      {unit ? won(value) : num(value)}
    </span>
  );
}

export interface ChangeProps {
  /** 등락률 % */
  pct: number | null | undefined;
  /** 함께 보여 줄 등락 금액 */
  amount?: number | null;
  digits?: number;
  className?: string;
}

/** 등락. "+1.23%", 금액을 주면 "+1,200원 (1.23%)" */
export function Change({ pct: value, amount, digits = 2, className }: ChangeProps) {
  // 반올림해서 0.00% 로 보이는 값은 색도 그대로여야 한다. 부호 없이 색만 남으면 뜻을 알 수 없다
  const seen = value == null ? null : Number(value.toFixed(digits));
  const size = value == null ? null : Math.abs(value);
  return (
    <span className={cx(dirClass(amount ?? seen), className)}>
      {amount === undefined ? pct(value, digits) : `${signedWon(amount)} (${share(size, digits)})`}
    </span>
  );
}
