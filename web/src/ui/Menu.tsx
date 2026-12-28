import type { KeyboardEvent } from 'react';
import { Icon, type IconName } from './Icon';
import { Popover, type PopoverProps } from './Popover';
import styles from './Menu.module.css';

export interface MenuItem {
  label: string;
  icon?: IconName;
  /** 여럿 가운데 하나를 고르는 목록이면 지금 고른 것인지 */
  checked?: boolean;
  /** 오른쪽 끝에 흐리게 붙는 짧은 설명 */
  hint?: string;
  danger?: boolean;
  disabled?: boolean;
  onSelect: () => void;
}
export interface MenuProps extends Pick<PopoverProps, 'label' | 'trigger' | 'align'> {
  /** 'line' 은 가르는 줄 */
  items: (MenuItem | 'line')[];
}

const itemsIn = (box: Element) => [...box.querySelectorAll<HTMLElement>('button:not(:disabled)')];

/** 위아래 화살표, Home, End 로 옮겨 다닌다. 끝에서 더 가면 반대쪽으로 돈다 */
function move(e: KeyboardEvent<HTMLElement>) {
  const items = itemsIn(e.currentTarget);
  const at = items.indexOf(document.activeElement as HTMLElement);
  const to = { ArrowDown: at + 1, ArrowUp: at < 0 ? -1 : at - 1, Home: 0, End: -1 }[e.key];
  if (to === undefined) return;
  e.preventDefault();
  items.at(to % items.length)?.focus();
}

/** 할 일이나 고를 것의 목록. 고르면 닫힌다 */
export function Menu({ label, trigger, align, items }: MenuProps) {
  return (
    <Popover
      label={label} trigger={trigger} align={align} role="menu" className={styles.menu} onKeyDown={move}
      firstFocus={(box) => box.querySelector<HTMLElement>('[aria-checked=true]') ?? itemsIn(box)[0] ?? null}
    >
      {(close) =>
        items.map((item, i) =>
          item === 'line' ? (
            <div key={i} role="separator" className={styles.line} />
          ) : (
            <button
              key={i} type="button" tabIndex={-1} className={styles.item}
              disabled={item.disabled} data-danger={item.danger || undefined}
              role={item.checked === undefined ? 'menuitem' : 'menuitemradio'} aria-checked={item.checked}
              onClick={() => {
                close(); // 먼저 닫아야 초점이 버튼으로 돌아간 뒤에 대화창 같은 다음 화면이 열린다
                item.onSelect();
              }}
            >
              {item.icon && <Icon name={item.icon} size={18} />}
              <span className={styles.label}>{item.label}</span>
              {item.hint && <span className={styles.hint}>{item.hint}</span>}
              {item.checked && <Icon name="check" size={16} />}
            </button>
          ),
        )
      }
    </Popover>
  );
}
