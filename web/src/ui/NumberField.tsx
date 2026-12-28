import { useRef, useState, type ChangeEvent, type ComponentProps, type CompositionEvent } from 'react';
import { ChipButton } from './Chip';
import { cx } from './cx';
import { Field, type ControlProps, type FieldProps } from './Field';
import { Icon } from './Icon';
import { caretAfter, clamp, readable, round, stepFrom, tidy, toNumber } from './number';
import styles from './NumberField.module.css';

type Own = keyof FieldProps | keyof ControlProps | 'value' | 'onChange' | 'min' | 'max' | 'step';

export interface NumberFieldProps extends FieldProps, Omit<ComponentProps<'input'>, Own> {
  /** 비어 있으면 null */
  value: number | null;
  /** 칠 때마다 부른다. 치는 동안에는 min 과 max 를 벗어난 값이 올 수 있고, 칸을 떠날 때 범위 안의 값으로 한 번 더 부른다 */
  onChange: (value: number | null) => void;
  min?: number;
  max?: number;
  /**
   * 칸을 떠나도 친 값을 고치지 않는다. 칸을 떠나게 한 클릭이 주문 버튼이면, 사용자가 보지 못한 값으로 주문이 나가기 때문이다.
   * 이렇게 쓰면 보내기 전에 값을 따로 살펴야 한다.
   */
  asTyped?: boolean;
  /** 주면 −, + 버튼이 생기고 위아래 화살표로도 바뀐다. 호가처럼 값에 따라 다르면 함수로 준다 */
  step?: number | ((value: number) => number);
  /** 소수점 아래 자릿수. 비우면 정수만 */
  digits?: number;
  /** 숫자 뒤에 붙는 단위. "원", "주", "%" */
  unit?: string;
  /** 누를 때마다 더해지는 금액 버튼. [100_000, 1_000_000] → +10만, +100만. 치는 금액을 한글로도 읽어 준다 */
  quick?: readonly number[];
}

/** 1조부터는 받지 않는다. 모의투자에서 그만한 수를 쓸 일은 없고, 자릿수가 끝없이 늘면 버튼의 글자가 넘친다 */
const TOO_BIG = 1e12;

/** 숫자 입력. 치는 동안 쉼표를 넣어 주고, 숫자가 아닌 글자는 받지 않는다 */
export function NumberField({
  label, hideLabel, hint, error, size, className, // 이름표와 설명
  value, onChange, min = -Infinity, max = Infinity, asTyped, step, digits = 0, unit = '', quick,
  disabled, onBlur, onKeyDown, ...input
}: NumberFieldProps) {
  const ref = useRef<HTMLInputElement>(null);
  // 치는 중인 글자. "1." 처럼 아직 숫자로 못 적는 모양을 지키고, 밖에서 값을 바꾸면 버린다
  const [draft, setDraft] = useState<string | null>(null);
  const [composing, setComposing] = useState(false); // 한글을 조합하는 중이면 친 글자를 그대로 둔다. 고치면 숫자와 커서를 잃는다
  const shape = { digits, negative: min < 0 };
  const settled = value === null ? '' : tidy(String(round(value, digits)), shape);
  const text = draft !== null && (composing || toNumber(draft) === value) ? draft : settled;

  function edit(box: HTMLInputElement) {
    const next = tidy(box.value, shape);
    if (Math.abs(toNumber(next) ?? 0) >= TOO_BIG) return; // 받지 않으면 치기 전의 글자가 그대로 남는다
    const caret = caretAfter(next, tidy(box.value.slice(0, box.selectionStart ?? undefined), shape));
    box.value = next; // 다시 그리기 전에 직접 고쳐야 커서가 끝으로 튀지 않는다
    box.setSelectionRange(caret, caret);
    setDraft(next);
    onChange(toNumber(next));
  }
  function onType(e: ChangeEvent<HTMLInputElement>) {
    if (composing) setDraft(e.target.value); // 조합이 끝난 뒤에 고친다
    else edit(e.target);
  }
  function settle(next: number) {
    setDraft(null);
    onChange(round(clamp(next, min, max), digits));
  }
  function stepBy(dir: 1 | -1) {
    if (step !== undefined) settle(stepFrom(value ?? Math.max(min, 0), dir, step, digits));
  }

  return (
    <Field {...{ label, hideLabel, error, size, className }} hint={quick && value ? readable(value) + unit : hint}>
      {({ className: box, ...control }) => (
        <>
          <div
            className={cx(box, styles.box, disabled && styles.disabled)}
            onMouseDown={(e) => {
              if ((e.target as Element).closest('input, button')) return;
              e.preventDefault(); // 단위나 여백을 눌러도 칸에 초점이 간다
              ref.current?.focus();
            }}
          >
            <input
              autoComplete="off" {...input} {...control} ref={ref} type="text" disabled={disabled}
              inputMode={shape.negative ? 'text' : digits ? 'decimal' : 'numeric'}
              role="spinbutton" aria-valuenow={value ?? undefined} aria-valuetext={text ? text + unit : undefined}
              aria-valuemin={Number.isFinite(min) ? min : undefined}
              aria-valuemax={Number.isFinite(max) ? max : undefined}
              value={text} onChange={onType}
              onCompositionStart={(e: CompositionEvent<HTMLInputElement>) => {
                setComposing(true);
                setDraft(e.currentTarget.value);
              }}
              onCompositionEnd={(e: CompositionEvent<HTMLInputElement>) => {
                setComposing(false);
                edit(e.currentTarget);
              }}
              onBlur={(e) => {
                if (value === null || asTyped) setDraft(null);
                else settle(value);
                onBlur?.(e);
              }}
              onKeyDown={(e) => {
                if (step !== undefined && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
                  e.preventDefault();
                  stepBy(e.key === 'ArrowUp' ? 1 : -1);
                }
                onKeyDown?.(e);
              }}
            />
            {unit && <span className={styles.unit}>{unit}</span>}
            {/* 글자판으로는 화살표가 같은 일을 하므로 Tab 에서는 건너뛴다 */}
            {step !== undefined && (
              <span className={styles.steps}>
                <button
                  type="button" tabIndex={-1} aria-label={`${label} 줄이기`} onClick={() => stepBy(-1)}
                  disabled={disabled || (value !== null && value <= min)}
                >
                  <Icon name="minus" size={16} />
                </button>
                <button
                  type="button" tabIndex={-1} aria-label={`${label} 늘리기`} onClick={() => stepBy(1)}
                  disabled={disabled || (value !== null && value >= max)}
                >
                  <Icon name="plus" size={16} />
                </button>
              </span>
            )}
          </div>
          {quick && (
            <div className={styles.quick}>
              {quick.map((add) => (
                <ChipButton key={add} disabled={disabled} onClick={() => settle((value ?? 0) + add)}>
                  +{readable(add)}
                </ChipButton>
              ))}
            </div>
          )}
        </>
      )}
    </Field>
  );
}
