import { useEffect, useRef, useState } from 'react';
import { closeToast, useToasts, type ToastItem } from '../state/toast';
import { IconButton } from './Button';
import { Icon, type IconName } from './Icon';
import styles from './Toaster.module.css';

const ICON: Record<ToastItem['level'], IconName> = { info: 'info', good: 'check', warn: 'warning', bad: 'warning' };

/** toast() 로 띄운 알림이 나오는 자리. Shell 이 한 번 둔다 */
export function Toaster() {
  const ref = useRef<HTMLDivElement>(null);
  const toasts = useToasts();
  const newest = toasts.at(-1)?.id;

  // 다시 띄우면 맨 위로 올라와서, 나중에 열린 대화창에도 가리지 않는다
  useEffect(() => {
    const stack = ref.current!;
    const first = !stack.matches(':popover-open'); // 떠 있는 알림은 자리를 옮기지 않는다
    stack.hidePopover();
    if (newest === undefined) return;
    if (first) delete stack.dataset.side;
    stack.showPopover();
    if (first && covers(stack, pressed.current)) stack.dataset.side = isRight(pressed.current!) ? 'left' : 'right';
  }, [newest]);

  /** 마지막으로 누른 버튼. 알림은 대개 그 버튼 때문에 뜨고, 이어서 또 누를 수도 있다 */
  const pressed = useRef<Element | null>(null);
  useEffect(() => {
    const press = (e: PointerEvent) => {
      pressed.current = (e.target as Element).closest('button');
    };
    addEventListener('pointerdown', press, true);
    return () => removeEventListener('pointerdown', press, true);
  }, []);

  return (
    <>
      <Spoken newest={toasts.at(-1)} />
      <div ref={ref} popover="manual" role="region" aria-label="방금 온 알림" className={styles.stack}>
        {toasts.map((t) => (
          <Toast key={t.id} item={t} />
        ))}
      </div>
    </>
  );
}

/** 알림 셋이 쌓였을 때의 높이(px) */
const TALLEST = 200;
/** 알림이 셋까지 쌓이면 그 버튼을 가리는지. 사라진 버튼은 넓이가 없다 */
function covers(stack: Element, button: Element | null): boolean {
  const [a, b] = [stack.getBoundingClientRect(), button?.getBoundingClientRect()];
  return !!b && b.width > 0 && a.left < b.right && b.left < a.right && a.bottom - TALLEST < b.bottom && b.top < a.bottom;
}
const isRight = (button: Element) => {
  const { left, right } = button.getBoundingClientRect();
  return left + right > innerWidth;
};

/**
 * 화면 낭독기가 새 알림을 읽는 자리. 보이는 알림은 숨겼다 다시 띄우므로, 그 안의 글은 읽지 않는 낭독기가 있다.
 * 여기는 늘 화면에 있고 글만 바뀐다. 맨 위의 알림이 닫혀도 그 아래의 옛 알림을 다시 읽지 않는다.
 */
function Spoken({ newest }: { newest: ToastItem | undefined }) {
  const [said, setSaid] = useState(newest);
  if (newest ? newest.id > (said?.id ?? 0) : said) setSaid(newest);
  const urgent = said?.level === 'bad';
  const words = said && <span key={said.id}>{[said.title, said.text].filter(Boolean).join('. ')}</span>;
  return (
    <>
      <div role="status" className="sr-only">{!urgent && words}</div>
      <div role="alert" className="sr-only">{urgent && words}</div>
    </>
  );
}

function Toast({ item }: { item: ToastItem }) {
  const [held, setHeld] = useState(false); // 버튼에 마우스를 올리거나 초점이 있는 동안은 사라지지 않는다
  const { id, level, title, text, action } = item;
  const close = () => closeToast(id);

  useEffect(() => {
    if (held) return;
    const timer = setTimeout(() => closeToast(id), level === 'warn' || level === 'bad' ? 8_000 : 4_000);
    return () => clearTimeout(timer);
  }, [held, id, level]);

  return (
    <div
      className={styles.toast}
      onPointerEnter={() => setHeld(true)} onPointerLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)} onBlur={() => setHeld(false)}
    >
      <Icon name={ICON[level]} />
      <div className={styles.text}>
        {title && <strong>{title}</strong>}
        <span>{text}</span>
      </div>
      {action && (
        <button
          type="button" className={styles.action}
          onClick={() => {
            close();
            action.onClick();
          }}
        >
          {action.label}
        </button>
      )}
      <IconButton icon="close" label="알림 닫기" size="s" className={styles.close} onClick={close} />
    </div>
  );
}
