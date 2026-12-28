import { useId, type ComponentProps, type CSSProperties } from 'react';
import { cx } from './cx';
import styles from './Slider.module.css';

type Own = 'type' | 'value' | 'onChange' | 'min' | 'max' | 'step' | 'size';

export interface SliderProps extends Omit<ComponentProps<'input'>, Own> {
  label: string;
  /** 이름과 값을 화면에서 감춘다 */
  hideLabel?: boolean;
  value: number;
  /** 끄는 동안 계속 부른다 */
  onChange: (value: number) => void;
  min: number;
  max: number;
  step?: number;
  /** 값을 읽을 글자로. (v) => `${v}배` */
  format?: (value: number) => string;
}

/** 정확한 숫자보다 느낌이 중요한 값을 끌어서 정한다. 화살표, Home, End 로도 움직인다 */
export function Slider({
  label, hideLabel, value, onChange, min, max, step = 1, format = String, className, ...input
}: SliderProps) {
  const id = useId();
  const filled = max > min ? ((value - min) / (max - min)) * 100 : 0;
  return (
    <div className={cx(styles.slider, className)}>
      <div className={hideLabel ? 'sr-only' : styles.head}>
        <label htmlFor={id}>{label}</label>
        <output htmlFor={id}>{format(value)}</output>
      </div>
      <input
        {...input} id={id} type="range" min={min} max={max} step={step} value={value}
        aria-valuetext={format(value)} style={{ '--filled': `${filled}%` } as CSSProperties}
        onChange={(e) => onChange(e.target.valueAsNumber)}
      />
    </div>
  );
}
