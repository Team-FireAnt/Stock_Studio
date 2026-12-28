import { useId, type ComponentProps, type ReactNode } from 'react';
import { cx } from './cx';
import { Icon } from './Icon';
import styles from './Field.module.css';

export interface FieldProps {
  /** 입력 칸의 이름. 언제나 적는다 */
  label: string;
  /** 이름을 화면에서 감춘다. 옆에 있는 글자로 뜻이 분명할 때만. 화면 낭독기는 계속 읽는다 */
  hideLabel?: boolean;
  /** 칸 아래의 설명 */
  hint?: ReactNode;
  /** 있으면 설명 대신 이 문장이 빨갛게 나온다 */
  error?: string | null;
  /** 칸의 높이. s 32px, m 40px */
  size?: 's' | 'm';
  className?: string;
}
/** 입력 요소에 그대로 넘기는 속성 */
export interface ControlProps {
  id: string;
  className: string;
  'aria-describedby': string | undefined;
  'aria-invalid': true | undefined;
}

/**
 * 이름, 입력 칸, 설명 한 벌. TextField, NumberField, Select 로 안 되는 입력 요소에 같은 이름표와 겉모습을 붙일 때 쓴다.
 *
 *   <Field label="메모">{(control) => <textarea {...control} value={memo} onChange={…} />}</Field>
 */
export function Field({
  label, hideLabel, hint, error, size = 'm', className, children,
}: FieldProps & { children: (control: ControlProps) => ReactNode }) {
  const id = useId();
  const note = error || hint;
  return (
    <div className={cx(styles.field, size === 's' && styles.small, className)}>
      <label htmlFor={id} className={hideLabel ? 'sr-only' : styles.label}>
        {label}
      </label>
      {children({
        id,
        className: styles.input!,
        'aria-describedby': note ? `${id}-note` : undefined,
        'aria-invalid': error ? true : undefined,
      })}
      {note && (
        <div id={`${id}-note`} className={cx(styles.note, !!error && styles.error)}>
          {note}
        </div>
      )}
    </div>
  );
}

type Own = keyof FieldProps | keyof ControlProps | 'value' | 'onChange';

export interface TextFieldProps extends FieldProps, Omit<ComponentProps<'input'>, Own> {
  value: string;
  onChange: (value: string) => void;
}

/** 글자 입력. 날짜는 type="date" 로 쓰고 값은 "2026-12-24" 모양이다. 숫자는 NumberField 를 쓴다 */
export function TextField({
  label, hideLabel, hint, error, size, className, value, onChange, ...input
}: TextFieldProps) {
  return (
    <Field {...{ label, hideLabel, hint, error, size, className }}>
      {(control) => (
        <input
          type="text" autoComplete="off" {...input} {...control}
          value={value} onChange={(e) => onChange(e.target.value)}
        />
      )}
    </Field>
  );
}

export interface SelectProps<T extends string> extends FieldProps, Omit<ComponentProps<'select'>, Own | 'children'> {
  value: T;
  onChange: (value: T) => void;
  options: readonly { value: T; label: string; disabled?: boolean }[];
}

/** 여럿 가운데 하나. 보기가 여섯을 넘거나 자리가 좁을 때 쓰고, 그보다 적으면 Segmented 가 빠르다 */
export function Select<T extends string>({
  label, hideLabel, hint, error, size, className, value, onChange, options, ...select
}: SelectProps<T>) {
  return (
    <Field {...{ label, hideLabel, hint, error, size, className }}>
      {(control) => (
        <div className={styles.select}>
          <select {...select} {...control} value={value} onChange={(e) => onChange(e.target.value as T)}>
            {options.map((o) => (
              <option key={o.value} value={o.value} disabled={o.disabled}>
                {o.label}
              </option>
            ))}
          </select>
          <Icon name="chevron-down" size={16} />
        </div>
      )}
    </Field>
  );
}
