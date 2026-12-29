import { useState } from 'react';
import { Button, ChipButton, NumberField } from '../../ui';
import styles from './RangeForm.module.css';
import { money, percent, rangeText, toRange, type Filters } from './view';

/** 자주 쓰는 구간. [이상, 이하] 이고 비운 쪽은 정하지 않는다 */
type Preset = readonly [number | undefined, number | undefined];

interface RangeDef {
  low: 'min_change' | 'min_value' | 'min_price';
  /** 이하를 정할 수 없으면 null */
  high: 'max_change' | 'max_price' | null;
  /** 칸에 적는 숫자 1 이 뜻하는 값과 그 이름 */
  scale: number;
  unit: string;
  digits: number;
  least: number;
  most: number;
  presets: readonly Preset[];
}
const RANGES: Record<'change' | 'value' | 'price', RangeDef> = {
  change: {
    low: 'min_change', high: 'max_change', scale: 1, unit: '%', digits: 1, least: -30, most: 30,
    presets: [[3, undefined], [5, undefined], [10, undefined], [undefined, -3], [undefined, -5]],
  },
  value: {
    low: 'min_value', high: null, scale: 1e8, unit: '억원', digits: 0, least: 0, most: 1e6,
    presets: [[1e10, undefined], [5e10, undefined], [1e11, undefined], [5e11, undefined]],
  },
  price: {
    low: 'min_price', high: 'max_price', scale: 1, unit: '원', digits: 0, least: 0, most: 1e8,
    presets: [[undefined, 1e4], [1e4, 5e4], [5e4, 1e5], [1e5, undefined]],
  },
};

interface RangeFormProps {
  kind: keyof typeof RANGES;
  filters: Filters;
  onApply: (next: Filters) => void;
}

/** 얼마 이상, 얼마 이하. 자주 쓰는 구간은 한 번에 고르고, 아니면 숫자를 적는다 */
export function RangeForm({ kind, filters, onApply }: RangeFormProps) {
  const { low, high, scale, unit, digits, least, most, presets } = RANGES[kind];
  const min = filters[low];
  const max = high === null ? undefined : filters[high];
  const [from, setFrom] = useState(min === undefined ? null : min / scale);
  const [to, setTo] = useState(max === undefined ? null : max / scale);

  const apply = (next: Preset) => onApply({ [low]: next[0], ...(high !== null && { [high]: next[1] }) });
  const field = { unit, digits, min: least, max: most, hideLabel: true, size: 's' } as const;
  return (
    <form
      className={styles.form}
      onSubmit={(e) => {
        e.preventDefault();
        apply(toRange(from && from * scale, to && to * scale));
      }}
    >
      <div className={styles.presets}>
        {presets.map((preset) => (
          <ChipButton
            key={preset.join()} selected={preset[0] === min && preset[1] === max}
            onClick={() => apply(preset)}
          >
            {rangeText(...preset, kind === 'change' ? percent : money)}
          </ChipButton>
        ))}
      </div>
      <div className={styles.fields}>
        <NumberField {...field} label="이상" value={from} onChange={setFrom} placeholder="이상" />
        {high !== null && (
          <>
            <span aria-hidden>~</span>
            <NumberField {...field} label="이하" value={to} onChange={setTo} placeholder="이하" />
          </>
        )}
        <Button type="submit" kind="primary" size="s">적용</Button>
      </div>
    </form>
  );
}
