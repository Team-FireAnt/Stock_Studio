import { useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Button } from '../Button';
import { cx } from '../cx';
import { Empty } from '../Empty';
import { Splitter } from '../Splitter';
import styles from './Desk.module.css';
import { Editor } from './Editor';
import { frame, place, resize, restore, type Board, type Border, type Placed } from './layout';
import { TabBar } from './TabBar';
import { panelsOf, treeAt, type Arrangement, type Rules } from './tree';
import type { DeskState } from './useDesk';
import { useHeld } from './useHeld';
import { useKeptScroll } from './useKeptScroll';
import { namesOf } from './words';

export interface DeskProps<N extends string> {
  /** useDesk 가 돌려준 것 */
  desk: DeskState<N>;
  /** 패널마다의 내용. 판에 나와 있는 것만 그린다 */
  panels: Record<N, ReactNode>;
  /** 주면 패널을 옮기고 더하고 빼는 중이다. 마치면 부른다 */
  onDone?: () => void;
  /** 크기를 바꾸지 못하게 한다. 내용을 읽는 동안의 빈자리에 쓴다 */
  still?: boolean;
  className?: string;
}

/** 끌고 있는 경계. 언제나 잡았을 때의 배치에서 계산해야 반올림한 것이 쌓이지 않는다 */
interface Pull {
  from: Arrangement;
  board: Board;
  placed: Placed;
  now: Arrangement;
}

/**
 * 패널을 놓는 판. 패널 사이를 끌면 크기가 바뀌고, 편집하는 동안에는 패널을 끌어 옮긴다.
 * 패널은 모두 형제이고 계산한 자리에 놓인다. 그래서 어디로 옮겨도 다시 만들어지지 않고, 차트의 자리나 쓰던 글이 그대로 남는다.
 */
export function Desk<N extends string>({ desk, panels, onDone, still, className }: DeskProps<N>) {
  const { plan, arrangement, fit, save } = desk;
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, room: 0 });
  const { drawn: pull, latest, hold } = useHeld<Pull>();
  useKeptScroll(box, panelsOf(arrangement.root).join());

  // 그리기 전에 재야 배치가 두 번 바뀌어 보이지 않는다
  useLayoutEffect(() => {
    const look = () => {
      const next = measure(box.current!);
      setSize((old) => (old.width === next.width && old.room === next.room ? old : next));
      fit(besideScrollBar(next.width));
    };
    look();
    const seen = new ResizeObserver(look);
    seen.observe(box.current!);
    return () => seen.disconnect();
  }, [fit, arrangement]);

  // 끄는 도중에 창의 너비가 바뀌어 다른 배치가 되면 끌던 것은 그만둔다
  useLayoutEffect(() => () => hold(null), [plan]);

  if (!plan) return <div ref={box} className={cx(styles.desk, className)} />;

  const { rules, flow } = plan;
  const editing = onDone !== undefined;
  const flowing = flow !== undefined && !editing;
  const boardOf = ({ width, room }: typeof size): Board => ({ rules, width, room: flow ? 0 : room });
  const board = boardOf(size);
  // 내려 보는 판은 끄는 동안 창을 채우느라 늘리지 않고 짧아지지도 않게 한다. 그러면 경계가 마우스에서 달아난다
  const placed = place(pull?.now ?? arrangement, pull?.placed.long ? { ...board, room: 0 } : board);
  const need = Math.max(placed.need, pull?.placed.need ?? 0);

  function change(border: Border, index: number, to: number) {
    const start = latest.current;
    if (start) hold({ ...start, now: resize(start.from, start.board, start.placed.borders[index]!, to) });
    else save(resize(arrangement, board, border, to));
  }
  function release() {
    if (latest.current) save(latest.current.now);
    hold(null);
  }
  const show = (name: string) => void desk.show(name as N);
  return (
    <div
      ref={box} data-flow={flowing ? '' : undefined} data-pulled={pull ? '' : undefined}
      className={cx(styles.desk, className)}
    >
      {!flowing && <div className={styles.floor} style={{ height: need }} />}
      {placed.seats.flatMap(({ group, box: seat, body }) => [
        !editing && group.tabs.length > 1 && (
          <TabBar key={`tabs ${group.tabs.join()}`} group={group} rules={rules} at={flowing ? undefined : seat} onShow={show} />
        ),
        ...group.tabs.map((name) => (
          <div
            key={name} className={styles.slot} inert={editing} data-behind={name === group.shown ? undefined : ''}
            style={flowing ? undefined : frame(body)}
          >
            <div className={styles.panel} style={{ height: flow?.[name] ?? '100%' }}>{panels[name as N]}</div>
          </div>
        )),
      ])}
      {placed.seats.length === 0 && (
        <Empty
          icon="layout-3" title="보이는 패널이 없어요" className={styles.empty}
          text={editing ? '아래에서 더할 패널을 고르세요.' : '패널 편집에서 골라 더하거나 처음 배치로 돌릴 수 있어요.'}
          action={!editing && <Button onClick={() => save(null)}>처음 배치로</Button>}
        />
      )}
      {!still && !flow && placed.borders.map((border, i) => (
        <Splitter
          key={`${plan.name} ${border.path.join()} ${border.line}`}
          axis={border.dir === 'row' ? 'x' : 'y'} label={nameOf(border, arrangement, rules)}
          value={border.at} limits={[border.min, border.max]} style={{ position: 'absolute', ...frame(border.box) }}
          onStart={() => hold({ from: arrangement, board, placed, now: arrangement })} onEnd={release}
          onChange={(to) => change(border, i, to)} onReset={() => save(restore(arrangement, board, border))}
        />
      ))}
      {editing && (
        // 창의 너비가 바뀌어 다른 배치가 되면 편집도 처음부터 다시 한다
        <Editor
          key={plan.name} box={box} plan={plan} arrangement={arrangement} placed={placed} boardNow={() => boardOf(measure(box.current!))}
          onSave={save} onShow={show} onDone={onDone}
        />
      )}
    </div>
  );
}

/** 판의 너비와, 창에 남은 자리를 꽉 채울 때의 높이. 지금 얼마나 긴지와 상관없이 잰다 */
function measure(box: HTMLElement) {
  const page = box.parentElement!;
  const others = page.getBoundingClientRect().height - box.getBoundingClientRect().height;
  const room = (parseFloat(getComputedStyle(page).minHeight) || 0) - others;
  return { width: box.clientWidth, room: Math.floor(room + 0.01) };
}

/**
 * 세로 스크롤 막대까지 있을 때의 너비. 배치는 이것으로 고른다.
 * 지금 너비로 고르면, 고른 배치가 창보다 긴지에 따라 막대가 생기고 없어지면서 두 배치가 끝없이 번갈아 나올 수 있다.
 */
function besideScrollBar(width: number): number {
  if (window.innerWidth > document.documentElement.clientWidth) return width; // 이미 있다
  const probe = document.createElement('div');
  probe.style.cssText = 'position: absolute; visibility: hidden; overflow: scroll; width: 50px; height: 50px';
  document.body.append(probe);
  const bar = probe.offsetWidth - probe.clientWidth; // 내용 위에 떠 있는 막대를 쓰는 기기에서는 0 이다
  probe.remove();
  return width - bar;
}

function nameOf({ path, line, dir }: Border, { root }: Arrangement, rules: Rules): string {
  const before = namesOf(panelsOf(treeAt(root, [...path, line])), rules);
  return `${before} ${dir === 'row' ? '오른쪽' : '아래쪽'} 경계`;
}
