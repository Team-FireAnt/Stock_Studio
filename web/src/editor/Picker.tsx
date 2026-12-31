import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { cx, TextField } from '../ui';
import styles from './Picker.module.css';

export interface PickerOption {
  /** 고르면 돌려줄 값 */
  value: string;
  label: string;
  /** 이름 옆에 흐리게 붙는 설명 */
  detail?: ReactNode;
  disabled?: boolean;
}

interface Props {
  label: string;
  placeholder: string;
  text: string;
  onText: (text: string) => void;
  options: readonly PickerOption[];
  /** options 가 지금 text 의 것인지. 아니면 Enter 를 기억해 두었다가 맞는 목록이 왔을 때 고른다 */
  ready: boolean;
  /** 지금 코드에 있는 값 */
  current: string | null;
  onPick: (value: string) => void;
  /** 목록 자리에 대신 보여 줄 것. 찾은 것이 없거나 아직 읽는 중일 때 */
  children?: ReactNode;
}

/** 글자를 쳐서 좁히고 화살표나 마우스로 하나를 고르는 목록 */
export function Picker({ label, placeholder, text, onText, options, ready, current, onPick, children }: Props) {
  const id = useId();
  const [active, setActive] = useState(0);
  const list = useRef<HTMLUListElement>(null);
  const optionId = (i: number) => `${id}-${i}`;

  // 찾는 말이 바뀌면 고를 수 있는 첫 줄부터 다시 시작한다
  const [shown, setShown] = useState(options);
  if (shown !== options) {
    setShown(options);
    setActive(Math.max(0, options.findIndex((o) => !o.disabled)));
  }
  useEffect(() => {
    list.current?.children[active]?.scrollIntoView({ block: 'nearest' });
  }, [active, options]);

  function pickActive() {
    const option = options[active];
    if (option && !option.disabled) onPick(option.value);
  }
  const [entered, setEntered] = useState(false); // 맞는 목록이 오기 전에 Enter 를 눌렀다
  useEffect(() => {
    if (!entered || !ready) return;
    setEntered(false);
    pickActive();
  }, [entered, ready]);

  function onKeyDown(e: KeyboardEvent) {
    if (e.nativeEvent.isComposing) return; // 한글을 조합하는 중의 Enter 는 글자를 끝내는 키다
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      let next = active + step;
      while (options[next]?.disabled) next += step;
      if (options[next]) setActive(next);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      setEntered(true);
    }
  }

  return (
    <div className={styles.picker}>
      <TextField
        label={label} hideLabel placeholder={placeholder} spellCheck={false}
        value={text} onKeyDown={onKeyDown}
        onChange={(next) => {
          onText(next);
          setEntered(false);
        }}
        role="combobox" aria-expanded={options.length > 0} aria-controls={id} aria-autocomplete="list"
        aria-activedescendant={options[active] ? optionId(active) : undefined}
      />
      <ul ref={list} id={id} role="listbox" aria-label={label} className={styles.list} hidden={!options.length}>
        {options.map((o, i) => (
          <li
            key={o.value} id={optionId(i)} role="option" aria-selected={o.value === current} aria-disabled={o.disabled}
            className={cx(styles.option, i === active && styles.active)}
            onPointerMove={() => !o.disabled && setActive(i)}
            onPointerDown={(e) => e.preventDefault()} // 초점은 글자를 치는 칸에 남긴다
            onClick={() => !o.disabled && onPick(o.value)}
          >
            <span className={styles.name}>{o.label}</span>
            {o.detail && <span className={styles.detail}>{o.detail}</span>}
          </li>
        ))}
      </ul>
      {children}
    </div>
  );
}
