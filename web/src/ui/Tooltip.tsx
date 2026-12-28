import { useEffect, useId, useRef, type ReactNode } from 'react';
import { putBeside } from './place';
import { Tips } from './tips';
import styles from './Tooltip.module.css';

/** 감싼 것에 마우스를 올리거나 Tab 으로 초점이 가면 짧은 설명이 뜬다. IconButton 은 label 이 저절로 뜨므로 감쌀 필요가 없다 */
export function Tooltip({ text, children }: { text: string; children: ReactNode }) {
  return (
    <span data-tip={text} className={styles.wrap}>
      {children}
    </span>
  );
}

const FOCUSABLE = 'button, a, input, select, textarea, [tabindex]';
/** 누르면 저마다 하는 일이 있는 것. 이런 것을 누를 때는 설명을 띄우지 않는다 */
const CONTROL = 'button, a, input, select, textarea, label, summary, [role="button"]';
/** 눌러서 연 판이 옆에 떠 있는지. 그때 설명을 띄우면 판의 첫 줄을 가린다 */
const OPEN = '[aria-expanded="true"]';
const isOpen = (owner: HTMLElement) => owner.matches(OPEN) || owner.querySelector(OPEN) !== null;

const inside = (box: Element, e: Event) => e.target instanceof Node && box.contains(e.target);
const tipOf = (e: Event) => (e.target instanceof Element ? e.target.closest<HTMLElement>('[data-tip]') : null);
/** 누른 자리의 설명. Help 이거나, 누를 것이 따로 없는 표 머리와 줄과 표시일 때만 */
function pressedTip(e: Event) {
  const owner = tipOf(e);
  if (!owner) return null;
  return owner.matches('[data-help]') || !(e.target as Element).closest(CONTROL) ? owner : null;
}

/** 설명 상자는 화면에 하나뿐이고 Shell 이 한 번 둔다. data-tip 이 붙은 것은 모두 이 상자를 쓴다 */
export function TooltipHost() {
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const box = ref.current!;
    const off = new AbortController();
    let described: Element | null = null;

    const tips = new Tips<HTMLElement>({
      show(owner) {
        const text = owner.dataset.tip;
        if (!owner.isConnected || !text || isOpen(owner)) return;
        box.textContent = text;
        box.showPopover();
        // Tooltip 의 감싸는 span 은 크기가 없어서 안쪽 것을 기준으로 삼는다
        const anchor = owner.matches(`.${styles.wrap}`) ? (owner.firstElementChild ?? owner) : owner;
        putBeside(anchor, box, 'center');
        const subject = owner.matches(FOCUSABLE) ? owner : owner.querySelector(FOCUSABLE);
        if (!subject || subject.getAttribute('aria-label')?.includes(text)) return; // 같은 말을 두 번 읽지 않게
        subject.setAttribute('aria-describedby', id);
        described = subject;
      },
      hide() {
        box.hidePopover();
        described?.removeAttribute('aria-describedby');
        described = null;
      },
    });

    const on = <K extends keyof DocumentEventMap>(type: K, f: (e: DocumentEventMap[K]) => void) =>
      document.addEventListener(type, f, { signal: off.signal, capture: true });
    on('pointerover', (e) => {
      if (e.pointerType === 'touch') return;
      if (inside(box, e)) tips.stay();
      else tips.over(tipOf(e));
    });
    on('focusin', (e) => {
      const next = tipOf(e);
      if (next && (e.target as Element).matches(':focus-visible')) tips.focus(next);
    });
    on('focusout', () => tips.close());
    // 설명이나 그 임자를 누를 때는 두고, 닫을지는 click 이 정한다
    on('pointerdown', (e) => {
      const owner = pressedTip(e);
      if (!inside(box, e) && (!owner || owner !== tips.owner)) tips.close();
    });
    on('click', (e) => {
      const owner = pressedTip(e);
      if (owner) tips.press(owner);
    });
    on('keydown', (e) => e.key === 'Escape' && tips.close());
    // 옆에서 따로 스크롤되는 목록은 상관없다
    on('scroll', (e) => tips.owner && (e.target as Node).contains(tips.owner) && tips.close());
    window.addEventListener('popstate', () => tips.close(), { signal: off.signal });
    return () => {
      off.abort();
      tips.close();
    };
  }, [id]);

  return <div ref={ref} id={id} role="tooltip" popover="manual" className={styles.tip} />;
}
