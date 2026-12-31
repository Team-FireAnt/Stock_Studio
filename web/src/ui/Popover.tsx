import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from 'react';
import { flushSync } from 'react-dom';
import { cx } from './cx';
import { putBeside, type Align } from './place';
import styles from './Popover.module.css';

/** 여는 버튼에 그대로 넘기는 속성. (props) => <Button {...props}>필터</Button> */
export interface TriggerProps {
  ref: RefObject<HTMLButtonElement | null>;
  popoverTarget: string;
  'aria-expanded': boolean;
  'aria-haspopup': 'dialog' | 'menu';
}

export interface PopoverProps {
  /** 열린 판의 이름. 화면 낭독기가 읽는다 */
  label: string;
  /** 여는 버튼. Button 이나 IconButton 이어야 한다 */
  trigger: (props: TriggerProps) => ReactNode;
  /** 판을 버튼의 왼쪽 끝(start), 가운데, 오른쪽 끝(end) 가운데 어디에 맞출지 */
  align?: Align;
  /** 판을 버튼 말고 다른 것 옆에 놓을 때. 나란한 버튼 둘의 판을 같은 자리에 띄울 때 쓴다 */
  anchor?: RefObject<Element | null>;
  className?: string;
  /** 열려 있을 때만 그린다. 안에서 닫아야 하면 함수로 적어 close 를 받는다 */
  children: ReactNode | ((close: () => void) => ReactNode);
}
interface Inner extends PopoverProps {
  role?: 'dialog' | 'menu';
  onKeyDown?: (e: KeyboardEvent<HTMLDivElement>) => void;
  /** 열리면 초점을 둘 곳. 없으면 판 자체에 두어 Tab 이 안쪽부터 돌게 한다 */
  firstFocus?: (panel: HTMLElement) => HTMLElement | null;
}

/**
 * 버튼을 누르면 옆에 뜨는 판. 브라우저의 popover 를 쓰므로 바깥을 누르거나 Esc 를 누르면 닫히고, 초점은 버튼으로
 * 돌아오며, 넘치는 것을 자르는 상자 안에 있어도 잘리지 않는다.
 */
export function Popover({
  label, trigger, align = 'start', anchor: beside, className, children, role = 'dialog', onKeyDown, firstFocus,
}: Inner) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const close = () => panel.current?.hidePopover();

  useEffect(() => {
    const anchor = beside?.current ?? button.current;
    const box = panel.current;
    if (!open || !anchor || !box?.firstElementChild) return;
    const put = () => putBeside(anchor, box, align);
    // 판이 처음 보일 때와 안의 내용이 늘거나 줄 때 불린다. 화면에 그려지기 전이라 튀어 보이지 않는다
    const sized = new ResizeObserver(() => {
      // 이미 화면이 허락하는 만큼 길어서 안에서 스크롤하고 있으면, 내용이 늘어도 판의 자리는 그대로다
      if (!box.style.maxHeight || box.scrollHeight <= box.clientHeight) put();
    });
    sized.observe(box.firstElementChild);
    window.addEventListener('resize', put);
    // 버튼이 놓인 곳이 스크롤되면 따라간다. 판 안에서 스크롤하는 것은 상관없다
    const follow = (e: Event) => !box.contains(e.target as Node) && put();
    window.addEventListener('scroll', follow, { capture: true, passive: true });
    return () => {
      sized.disconnect();
      window.removeEventListener('resize', put);
      window.removeEventListener('scroll', follow, { capture: true });
    };
  }, [open, align, beside]);

  return (
    <>
      {trigger({ ref: button, popoverTarget: id, 'aria-expanded': open, 'aria-haspopup': role })}
      <div
        ref={panel} id={id} popover="auto" role={role} aria-label={label} tabIndex={-1}
        className={cx(styles.panel, className)}
        // 보이기 전에 내용을 채워야 처음부터 제 크기로 뜬다. 안에 든 메뉴가 열리고 닫힌 소식도 여기까지 올라오므로 제 것만 듣는다
        onBeforeToggle={(e) => {
          if (e.target !== e.currentTarget) return;
          if (e.newState === 'open') flushSync(() => setOpen(true));
          // 브라우저는 맨 바깥 판의 초점만 돌려놓는다. 판 안에서 연 메뉴가 닫히면 초점이 사라지므로 직접 옮긴다
          else if (e.currentTarget.contains(document.activeElement)) button.current?.focus({ preventScroll: true });
        }}
        onToggle={(e) => {
          if (e.target !== e.currentTarget) return;
          if (e.newState === 'closed') setOpen(false);
          else (firstFocus?.(e.currentTarget) ?? e.currentTarget).focus({ preventScroll: true });
        }}
        onKeyDown={onKeyDown}
      >
        {open && <div className={styles.body}>{typeof children === 'function' ? children(close) : children}</div>}
      </div>
    </>
  );
}
