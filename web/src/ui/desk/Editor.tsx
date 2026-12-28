import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent, type RefObject } from 'react';
import { flushSync } from 'react-dom';
import { Button, IconButton } from '../Button';
import { ChipButton } from '../Chip';
import { Icon } from '../Icon';
import { clamp } from '../number';
import { bestPlace, landing, type Landing } from './drop';
import { add, has, join, remove, step, type Side, type Target } from './edit';
import styles from './Editor.module.css';
import { Ghost } from './Ghost';
import { frame, type Board, type Placed } from './layout';
import type { Plan } from './plans';
import { TabBar } from './TabBar';
import { track, type Held } from './track';
import type { Arrangement } from './tree';
import { useHeld } from './useHeld';
import { toldOf, whereIs } from './words';

export interface EditorProps {
  box: RefObject<HTMLDivElement | null>;
  plan: Plan;
  arrangement: Arrangement;
  placed: Placed;
  /** 지금 잰 판. 창 크기가 바뀌었을 수 있어서 고칠 때마다 다시 잰다 */
  boardNow: () => Board;
  /** null 이면 처음 배치로 돌아간다 */
  onSave: (next: Arrangement | null) => void;
  onShow: (name: string) => void;
  onDone: () => void;
}

/** 끌고 있는 패널 */
interface Drag {
  name: string;
  at: Held;
  /** 놓으면 될 일. 놓을 수 없는 곳이면 null */
  landing: Landing | null;
  /** 미리 보기까지 들어가는 판의 높이. 끄는 동안 줄지 않아야 화면이 튀지 않는다 */
  tall: number;
}

const ARROWS: Record<string, Side> = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'above', ArrowDown: 'below' };
/** 판을 이만큼(px) 벗어날 때까지는 그쪽 끝에 놓는 것으로 본다. 아래에는 더할 패널이 있는 줄뿐이라 얼마든 벗어나도 된다 */
const OUT = 24;
const HINT = '패널을 끌어서 옮기세요. 창 너비마다 배치를 따로 기억해요.';
/** 키보드로 패널을 골랐을 때만 화면에도 보인다 */
const HELP = '화살표 키로 옮기고 Delete 키로 빼요. Shift를 누른 채 화살표 키를 누르면 그쪽 패널과 한자리에 탭으로 놓여요. Esc 키로 편집을 마쳐요.';

/** 편집하는 동안 판 위에 덮는 것들. 패널마다의 손잡이, 끄는 동안의 미리 보기, 더할 패널이 있는 줄 */
export function Editor({ box, plan, arrangement, placed, boardNow, onSave, onShow, onDone }: EditorProps) {
  const { rules } = plan;
  const { drawn: drag, latest, hold } = useHeld<Drag>();
  const stop = useRef(() => {});
  const bar = useRef<HTMLDivElement>(null);
  const help = useId();
  const [said, setSaid] = useState('');
  /** 처음 배치로 돌리기 전의 배치. 다른 것을 고치면 잊는다 */
  const [undo, setUndo] = useState<Arrangement | null>(null);

  const grips = () => [...box.current!.querySelectorAll<HTMLElement>('[data-grip]')];
  const gripOf = (name: string) => grips().find((grip) => grip.dataset.grip === name);
  const focus = (grip?: HTMLElement) => (grip ?? bar.current!.querySelector('button')!).focus({ preventScroll: true });
  /** 같은 말을 잇달아 해도 화면 낭독기가 다시 읽게 빈칸 하나로 다르게 한다 */
  const say = (words: string) => setSaid((old) => (old === words ? `${words}\u00a0` : words));

  useEffect(() => {
    focus(grips()[0]);
    if (plan.flow) box.current!.scrollIntoView(); // 휴대전화에서는 이때 패널이 모두 한 화면에 들어온다
  }, []);

  useEffect(() => () => stop.current(), []); // 끄는 도중에 편집이 끝나면 끌던 것은 그만둔다

  useEffect(() => {
    const key = (e: globalThis.KeyboardEvent) => {
      const open = document.querySelector('[popover="auto"]:popover-open, dialog[open]'); // 그것이 먼저 닫힌다
      if (e.key === 'Escape' && !open) onDone();
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [onDone]);

  // 손가락으로 집은 뒤에는 화면이 따라 움직이지 않게 한다. 집기 전부터 듣고 있어야 브라우저가 기다려 준다
  useEffect(() => {
    const desk = box.current!;
    const keep = (e: TouchEvent) => latest.current && e.preventDefault();
    desk.addEventListener('touchmove', keep, { passive: false });
    return () => desk.removeEventListener('touchmove', keep);
  }, [box, latest]);

  /** 배치를 바꾸고 무엇을 했는지 말한다. 이어서 고칠 수 있게 초점은 next 로 고른 패널에 둔다 */
  function change(to: Arrangement, words: string, next: () => HTMLElement | undefined) {
    flushSync(() => {
      onSave(to);
      setUndo(null);
      say(words);
    });
    focus(next());
    // 키보드로 고칠 때만 따라간다. 마우스로 놓은 것은 이미 보고 있어서, 화면까지 움직이면 놓친다
    if (next()?.matches(':focus-visible')) next()!.scrollIntoView({ block: 'nearest' });
  }
  const putAt = (name: string, target: Target) =>
    `${rules[name]!.label} 패널을 ${whereIs(name, target, arrangement.root, rules)} 놓았어요.`;
  function put(name: string) {
    const board = boardNow();
    const target = bestPlace(arrangement, board, name);
    change(add(arrangement, board, name, target), putAt(name, target), () => gripOf(name));
    gripOf(name)!.scrollIntoView({ block: 'nearest' });
  }
  function take(name: string) {
    const at = grips().indexOf(gripOf(name)!);
    change(remove(arrangement, boardNow(), name), `${rules[name]!.label} 패널을 뺐어요.`, () => grips()[at] ?? grips().at(-1));
  }
  function key(e: KeyboardEvent, name: string) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const side = ARROWS[e.key];
    if (side) {
      const done = (e.shiftKey ? join : step)(arrangement, boardNow(), name, side);
      const words = toldOf(name, side, done, rules);
      if (done) change(done.next, words, () => gripOf(name));
      else say(words);
    } else if (e.key === 'Delete' || e.key === 'Backspace') take(name);
    else return;
    e.preventDefault();
  }
  function reset() {
    onSave(undo);
    setUndo(undo ? null : arrangement);
    say(undo ? '고친 배치로 되돌렸어요.' : '처음 배치로 돌렸어요.');
  }

  function grab(e: PointerEvent<HTMLElement>, name: string) {
    if (!e.isPrimary || e.button !== 0) return;
    const board = boardNow();
    let tall = placed.height;
    function land(at: Held): Landing | null {
      const { left, top } = box.current!.getBoundingClientRect();
      const [x, y] = [at.x - left, at.y - top];
      if (x < -OUT || x > board.width + OUT || y < -OUT) return null;
      return landing(arrangement, board, name, clamp(x, 0, board.width - 1), clamp(y, 0, placed.height - 1));
    }
    stop.current = track(e, box.current!, {
      move(at) {
        const found = land(at);
        if (found) tall = Math.max(tall, found.box.y + found.box.h);
        hold({ name, at, landing: found, tall });
      },
      drop() {
        const found = latest.current!.landing;
        hold(null);
        if (!found?.target) return;
        change(found.next, putAt(name, found.target), () => gripOf(name));
      },
      cancel: () => hold(null),
    });
  }

  const offered = Object.keys(rules).filter((name) => !has(arrangement, name));
  const found = drag?.landing;
  return (
    <>
      <div className={styles.dock} data-long={placed.long ? '' : undefined}>
        <div
          ref={bar} role="region" aria-label="패널 편집" data-actions data-away={drag ? '' : undefined}
          className={styles.bar}
        >
          <p role="status" className={styles.said}>{said || HINT}</p>
          {offered.length > 0 && (
            <div role="group" aria-label="더할 패널" className={styles.offers}>
              {offered.map((name) => (
                <ChipButton
                  key={name} icon="plus" data-handle aria-label={`${rules[name]!.label} 더하기`}
                  onPointerDown={(e) => grab(e, name)} onClick={() => put(name)}
                >
                  {rules[name]!.label}
                </ChipButton>
              ))}
            </div>
          )}
          <Button size="s" disabled={!undo && arrangement === plan.first} onClick={reset}>
            {undo ? '되돌리기' : '처음 배치로'}
          </Button>
          <Button size="s" kind="primary" onClick={onDone}>완료</Button>
          <p id={help} className={styles.keys}>{HELP}</p>
        </div>
      </div>
      {placed.seats.map(({ group, box: seat, body }) => {
        const name = group.shown;
        const { label } = rules[name]!;
        return [
          group.tabs.length > 1 && (
            <TabBar key={`tabs ${group.tabs.join()}`} group={group} rules={rules} at={seat} onShow={onShow} />
          ),
          <div key={name} className={styles.cover} style={frame(body)} data-lifted={drag?.name === name ? '' : undefined}>
            <div
              role="application" aria-roledescription="옮길 수 있는 패널" aria-label={label} aria-describedby={help}
              tabIndex={0} data-grip={name} className={styles.grip}
              onPointerDown={(e) => grab(e, name)} onKeyDown={(e) => key(e, name)}
            >
              <span data-handle className={styles.handle}><Icon name="drag" />{label}</span>
            </div>
            <IconButton icon="close" size="s" label={`${label} 빼기`} tip="빼기" className={styles.out} onClick={() => take(name)} />
          </div>,
        ];
      })}
      {drag && <div className={styles.stretch} style={{ height: drag.tall }} />}
      {found && <div className={styles.preview} style={frame(found.box)} />}
      {drag && (
        <Ghost at={drag.at} name={rules[drag.name]!.label}>
          {!found ? '여기에는 놓을 수 없어요' : found.target ? whereIs(drag.name, found.target, arrangement.root, rules) : '제자리'}
        </Ghost>
      )}
    </>
  );
}
