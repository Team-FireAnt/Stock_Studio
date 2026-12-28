import {
  memo, useEffect, useLayoutEffect, useMemo, useRef, useState,
  type CSSProperties, type FocusEvent, type KeyboardEvent, type MouseEvent, type PointerEvent, type ReactNode, type RefObject,
} from 'react';
import { flushSync } from 'react-dom';
import type { Book, Quote } from '../api/types';
import { hm, hms, kst, num, pct } from '../format';
import { useDayName } from '../state/day';
import { useHas } from '../state/status';
import { cx, dirClass, Empty, Icon } from '../ui';
import { clamp } from '../ui/number';
import { emptyBook, END, fitRows, isFree, ladder, signs, spotAt, viewOf, type Ladder, type Level, type Side, type Spot } from './ladder';
import { Missing } from './Missing';
import styles from './OrderBook.module.css';

export interface OrderBookProps {
  /** 저장된 호가가 없으면 null. 지금 읽는 시세에 호가가 아예 없으면 가격만 그리고 그렇다고 적는다 */
  book: Book | null;
  /** 그 종목의 시세. 지금 가격, 고가, 저가를 그 가격의 줄에 적고, 상한가와 하한가를 양끝에 둔다. 전일 종가는 등락률의 기준이다 */
  quote: Pick<Quote, 'symbol' | 'price' | 'high' | 'low' | 'prev_close' | 'upper_limit' | 'lower_limit'>;
  /** 매도와 매수를 몇 단계씩 한눈에 보일지. 상자의 높이에 따라 줄거나 는다 */
  rows?: 5 | 10;
  /** 주면 줄을 눌러 그 가격을 고른다 */
  onPick?: (price: number) => void;
}

/**
 * 호가창. 왼쪽 위가 팔려는 수량, 오른쪽 아래가 사려는 수량이다. 매도는 파랑, 매수는 빨강이고, 가격의 색은 전일보다 높고 낮은 데에 쓴다.
 * 상한가와 하한가는 언제나 맨 위와 맨 아래에 있고, 그 사이의 모든 호가를 스크롤해 볼 수 있다. 놓인 상자를 채운다.
 */
export function OrderBook({ book, ...rest }: OrderBookProps) {
  const [box, height] = useHeight();
  const { symbol, price } = rest.quote;
  const known = useHas('book');
  const empty = useMemo(() => emptyBook(symbol), [symbol]);
  const shown = known || price === null ? book : empty;
  return (
    <div ref={box} className={styles.space}>
      {!shown && (known ? <Empty title="호가가 없어요" text="이 시각까지 받은 호가가 없어요." /> : <Missing what="호가" />)}
      {/* 숨어 있는 동안에는 그리지 않는다. 다른 종목은 가운데에서 다시 시작한다 */}
      {shown && height > 0 && <Board key={shown.symbol} {...rest} book={shown} known={known} height={height} />}
    </div>
  );
}

function useHeight(): [RefObject<HTMLDivElement | null>, number] {
  const box = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);
  useLayoutEffect(() => {
    const measure = () => setHeight(box.current!.clientHeight);
    measure(); // 그리기 전에 재야 처음에 빈 상자가 보이지 않는다
    const seen = new ResizeObserver(measure);
    seen.observe(box.current!);
    return () => seen.disconnect();
  }, []);
  return [box, height];
}

/** 스크롤해 둔 호가창을 이만큼(ms) 쓰지 않으면 매도와 매수가 만나는 곳으로 돌아간다 */
const BACK_MS = 10_000;
/**
 * 마우스가 이 위에 있거나 키보드로 쓰고 있는지. 스크롤하다가 마우스 밑의 줄이 사라지면 사파리는 나갔다는 이벤트를 보내지 않아서
 * 그때그때 묻는다. 손가락은 떼어도 :hover 가 남으므로 세지 않는다.
 */
const inUse = (box: Element) =>
  box.matches(':focus-visible, :has(:focus-visible)') || (matchMedia('(hover: hover)').matches && box.matches(':hover'));

/**
 * 목록을 어디에 놓을지. 건드리지 않으면 매도와 매수가 만나는 곳을 가운데에 두고 따라간다. 스크롤하면 그 자리를 붙들고 있다가
 * 한동안 쓰지 않으면 다시 따라간다. focus 는 키보드의 초점이 있는 줄이다.
 */
function useFollow(list: Ladder, row: number, each: number, focus: number) {
  const { levels } = list;
  const scroller = useRef<HTMLDivElement>(null);
  /** 사용자가 스크롤해 둔 자리. null 이면 따라간다 */
  const [held, setHeld] = useState<Spot | null>(null);
  const view = viewOf(list, each, held, focus);
  const { before, place, last } = view;
  // 맨 위에 두었던 가격이 호가 사이의 틈이 되어 사라졌으면 그 자리에 온 가격을 붙든다
  if (held && !levels.some((l) => l.id === held.level.id)) setHeld(spotAt(levels, place - before));

  const used = useRef(0);
  function hold(at: number) {
    used.current = Date.now();
    setHeld(spotAt(levels, at - before));
  }

  /** 마지막으로 놓으려던 자리와 실제로 놓인 자리(px). 화면을 줄여서 보면 사파리는 1px 다른 곳에 놓는다 */
  const put = useRef({ aim: 0, got: 0 });
  const top = place * row;
  useLayoutEffect(() => {
    if (Math.abs(top - put.current.aim) < 0.5) return;
    scroller.current!.scrollTop = top;
    put.current = { aim: top, got: scroller.current!.scrollTop };
  });
  function onScroll() {
    const got = clamp(scroller.current!.scrollTop, 0, last * row); // 사파리는 끝에서 튕기는 동안 끝을 넘은 값을 준다
    if (got === put.current.got) return; // 스스로 놓은 것이지 사용자가 스크롤한 것이 아니다
    put.current = { aim: got, got };
    flushSync(() => hold(got / row)); // 화면에 나오기 전에 새 줄을 그린다
  }

  const holding = held !== null;
  useEffect(() => {
    if (!holding) return;
    const timer = setInterval(() => {
      const box = scroller.current;
      if (!box) return; // 호가창이 사라진 바로 뒤에 한 번 더 불릴 수 있다
      if (inUse(box)) used.current = Date.now();
      else if (Date.now() - used.current >= BACK_MS) setHeld(null);
    }, 500);
    return () => clearInterval(timer);
  }, [holding]);

  return { scroller, view, holding, hold, onScroll, release: () => setHeld(null) };
}

/** 보이는 줄의 위아래로 더 그려 두는 줄. 빨리 스크롤해도 빈자리가 보이지 않을 만큼이다 */
const SPARE = 24;
/** 구석에 적는 고가와 저가의 높이(px) */
const NOTE = 40;
/** 줄마다 띄우면 스크롤을 멈출 때마다 아래의 가격을 가려서, 표의 머리에 한 번만 적는다 */
const HINT = '가격을 누르면 주문 가격에 들어가요';

interface BoardProps extends OrderBookProps {
  book: Book;
  /** 가격마다의 잔량을 아는지. 모르면 합계의 자리에 까닭을 적는다 */
  known: boolean;
  /** 상자의 높이(px) */
  height: number;
}

function Board({ book, known, quote, rows = 10, onPick, height }: BoardProps) {
  const list = useMemo(() => ladder(book, quote), [book, quote]);
  const { upper, lower, levels, middle } = list;
  const { prev_close: prevClose } = book.base ?? quote;
  const every = [upper, ...levels, lower].filter((l) => l !== null);
  const above = upper ? 1 : 0; // 목록보다 앞에 있는 줄 수
  const { row, each } = fitRows(height, rows, above * 2);
  const page = each * 2;

  /** 마지막으로 초점이 있던 줄, 그리고 지금 키보드의 초점이 이 안에 있는지 */
  const [stop, setStop] = useState<Level | null>(null);
  const [typing, setTyping] = useState(false);
  const current = typing ? every.find((l) => l.id === stop?.id) : undefined;
  const focus = current ? levels.indexOf(current) : -1;
  const { scroller, view, holding, hold, onScroll, release } = useFollow(list, row, each, focus);
  const { before, after, place, last } = view;

  const from = Math.round(place) - before; // 반 넘게 보이는 첫 줄
  const seen = levels.slice(Math.max(0, from), from + page);
  const { now, sign, away } = signs(book, quote, [upper, ...seen, lower].filter((l) => l !== null));
  /** Tab 으로 들어올 줄. 초점이 있던 줄이 보이지 않으면 매수 1호가이고, 그것도 보이지 않으면 맨 위의 줄이다 */
  const tab = current ?? seen.find((l) => l.id === stop?.id) ?? seen.find((l) => l === levels[middle]) ?? seen[0] ?? upper;

  /** 초점을 옮긴다. 목록의 자리는 이미 정했으니 그대로 두고, 창이 호가창보다 낮으면 그 줄이 보일 만큼만 화면을 움직인다 */
  function focusOn(what: string) {
    const to = scroller.current!.querySelector<HTMLElement>(what) ?? scroller.current!;
    to.focus({ preventScroll: true });
    to.scrollIntoView({ block: 'nearest' });
  }
  // 초점이 있던 가격이 호가 사이의 틈이 되어 사라지면 그 자리에 온 줄이 초점을 이어받는다
  const lost = typing && stop !== null && !current;
  useLayoutEffect(() => {
    if (!lost) return;
    const next = every.find((l) => l.price < stop.price) ?? every.at(-1);
    const button = next && scroller.current!.querySelector<HTMLElement>(`[data-id="${next.id}"] button`);
    if (button) button.focus({ preventScroll: true });
    else setTyping(false);
  }, [lost]);
  function back() {
    flushSync(() => {
      release();
      setStop(null);
    });
    if (typing) focusOn('[tabindex="0"]'); // 초점이 있던 버튼이 사라졌다
  }
  /** 그 줄이 다 보일 만큼만 스크롤한다 */
  function reveal(at: number) {
    const line = before + at;
    const next = clamp(clamp(place, line + 1 - page, line), 0, last);
    if (next !== place) hold(next);
  }
  function move(e: KeyboardEvent) {
    const steps: Record<string, number> = { ArrowUp: -1, ArrowDown: 1, PageUp: -page, PageDown: page, Home: -Infinity, End: Infinity };
    const at = every.findIndex((l) => l.id === idOf(e.target));
    if (at < 0 || !(e.key in steps)) return;
    e.preventDefault();
    const to = clamp(at + steps[e.key]!, 0, every.length - 1);
    flushSync(() => {
      reveal(to - above);
      setStop(every[to]!);
    });
    focusOn(`[data-id="${every[to]!.id}"] button`);
  }
  function focused(e: FocusEvent) {
    const id = idOf(e.target);
    const keys = e.target.matches(':focus-visible'); // 마우스로 누른 뒤에 남은 초점은 세지 않는다
    const level = every.find((l) => l.id === id);
    const at = level ? levels.indexOf(level) : -1;
    if (keys && at >= 0) reveal(at);
    if (level) setStop(level);
    setTyping(keys);
  }

  /** 마우스나 손가락이 누른 줄과 자리 */
  const pressed = useRef<{ id: string | undefined; x: number; y: number }>(null);
  const press = (e: PointerEvent) => {
    pressed.current = { id: idOf(e.target), x: e.clientX, y: e.clientY };
  };
  /** 누르고 떼는 사이에 목록이 한 칸 움직이면 클릭은 다른 줄에 온다. 제자리에서 뗐으면 눌렀던 가격을 고른다. 키보드로 누르면 detail 이 0 이다 */
  function pick(e: MouseEvent) {
    const down = e.detail > 0 ? pressed.current : null;
    const still = down && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 5;
    const id = still ? down.id : idOf(e.target);
    const level = every.find((l) => l.id === id);
    if (level) onPick!(level.price);
  }

  const line = (level: Level, index: number, label?: string) => (
    <Row
      key={level.id} {...level} index={index} now={level.price === now} prevClose={prevClose}
      label={label} sign={sign(level.price)} tab={onPick && (level === tab ? 0 : -1)}
    />
  );
  /** 보이는 줄과 그 둘레만 그리고, 나머지는 같은 높이의 빈자리로 둔다. 초점이 있는 줄은 멀어져도 남겨야 초점을 잃지 않는다 */
  const lines: ReactNode[] = [];
  let next = -before;
  const skipTo = (to: number) => {
    if (to > next) lines.push(<Gap key={`gap ${lines.length ? next : 'top'}`} height={(to - next) * row} side={to > middle ? 'bid' : 'ask'} />);
    next = to;
  };
  const [first, end] = [Math.max(0, from - SPARE), Math.min(levels.length, from + page + SPARE)];
  const draw = (to: number, end: number) => {
    skipTo(to);
    for (; next < end; next += 1) lines.push(line(levels[next]!, next + above + 2));
  };
  if (focus >= 0 && focus < first) draw(focus, focus + 1);
  draw(first, end);
  if (focus >= end) draw(focus, focus + 1);
  skipTo(levels.length + after);

  /** 고가나 저가를 적을 구석. 스크롤해서 그 자리에 잔량이 오면 반대쪽 구석에 적고, 거기도 비어 있지 않으면 적지 않는다 */
  const corner = (start: number, home: Side, other: Side) => {
    const under = levels.slice(Math.max(0, Math.floor(start)), Math.max(0, Math.ceil(start + NOTE / row)));
    return [home, other].find((cell) => isFree(under, cell, sign));
  };

  return (
    <div className={styles.board} style={{ '--row': `${row}px`, '--end': `${END}px`, '--fixed': above } as CSSProperties}>
      <div
        ref={scroller} className={styles.scroll} style={{ height: 2 * END + (page + above * 2) * row }}
        {...(!onPick && { tabIndex: 0, role: 'group', 'aria-label': '호가' })}
        onScroll={onScroll} onFocus={focused} onBlur={(e) => e.currentTarget.contains(e.relatedTarget) || setTyping(false)}
      >
        {/* 높이를 미리 정해 둔다. 사파리는 줄을 갈아 끼우는 도중의 짧은 표를 보고 스크롤한 자리를 당겨 버린다 */}
        <div style={{ height: 2 * END + (before + every.length + after) * row }}>
          <table
            aria-label="호가" aria-rowcount={every.length + 2} className={styles.book} data-pick={onPick && ''}
            onPointerDown={onPick && press} onClick={onPick && pick} onKeyDown={onPick && move}
          >
            {onPick && <caption className="sr-only">{HINT}</caption>}
            <thead>
              <tr aria-rowindex={1}>
                <th scope="col">매도<span className="sr-only"> 잔량</span></th>
                <th scope="col">
                  <span className={holding || away.now !== null ? 'sr-only' : undefined} data-tip={onPick && HINT}>가격</span>
                  {holding ? (
                    <button type="button" className={styles.back} onClick={back}>
                      <Icon name={place > before + middle - each ? 'chevron-up' : 'chevron-down'} size={12} />
                      {now === null ? '가운데로' : <span><span className={styles.word}>현재가 </span>{num(now)}</span>}
                      <span className="sr-only"> 자리로 돌아가기</span>
                    </button>
                  ) : (
                    away.now !== null && <b key={away.now} className={styles.now}><span className={styles.word}>현재가 </span>{num(away.now)}</b>
                  )}
                </th>
                <th scope="col">매수<span className="sr-only"> 잔량</span></th>
              </tr>
            </thead>
            {upper && <tbody className={styles.upper}>{line(upper, 2, '상한가')}</tbody>}
            <tbody>{lines}</tbody>
            {lower && <tbody className={styles.lower}>{line(lower, every.length + 1, '하한가')}</tbody>}
            <tfoot>
              <tr aria-rowindex={every.length + 2}>
                {/* 합계는 자릿수가 많아서 한 칸에 담는다 */}
                <td colSpan={3}>
                  {known ? (
                    <p className={styles.total}>
                      <span><span className="sr-only">매도 </span>{num(book.total_ask)}</span>
                      <span>합계</span>
                      <span><span className="sr-only">매수 </span>{num(book.total_bid)}</span>
                    </p>
                  ) : <p className={styles.unknown}>{onPick ? HINT : '호가 데이터가 없어 가격만 보여요'}</p>}
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      </div>
      <Away
        label="고가" price={away.high} top={seen[0]?.price} prevClose={prevClose} className={styles.high}
        cell={corner(place - before, 'bid', 'ask')}
      />
      <Away
        label="저가" price={away.low} top={seen[0]?.price} prevClose={prevClose} className={styles.low}
        cell={corner(place - before + page - NOTE / row, 'ask', 'bid')}
      />
    </div>
  );
}

const idOf = (target: EventTarget) => (target as Element).closest<HTMLElement>('[data-id]')?.dataset.id;
const changeOf = (price: number, prevClose: number | null) => (prevClose ? (price / prevClose - 1) * 100 : null);

interface RowProps extends Level {
  /** 표에서 몇 번째 줄인지. 다 그리지 않으므로 화면 낭독기에 알려 준다 */
  index: number;
  now: boolean;
  /** "상한가", "하한가" */
  label: string | undefined;
  /** "고가", "저가" */
  sign: string | null;
  prevClose: number | null;
  /** 누를 수 있는 호가창에만 있다. 줄이 많아 Tab 은 한 줄에서만 멈추고(0), 나머지는 화살표로 옮긴다(-1) */
  tab: 0 | -1 | undefined;
}

/** 호가는 1초에도 몇 번씩 바뀌지만 대부분의 줄은 그대로다. 바뀐 줄만 다시 그린다 */
const Row = memo(function Row({ id, index, price, side, quantity, size, now, label, sign, prevClose, tab }: RowProps) {
  const change = changeOf(price, prevClose);
  const taken = (
    <td>
      {quantity !== null && <><i className={styles.bar} style={{ scale: `${size} 1` }} /><span className={styles.side}>{num(quantity)}</span></>}
    </td>
  );
  const beside = (
    <td>
      {(label || sign) && <span className={styles.side}><em>{label}{label && sign ? <span>·{sign}</span> : sign}</em></span>}
    </td>
  );
  // 누를 수 있으면 버튼의 이름만 들어도 그 줄을 다 알아야 한다. 읽기만 하는 표에서는 옆 칸이 말해 준다
  const beyond = tab === undefined ? [] : [label, sign, quantity !== null && `잔량 ${num(quantity)}`];
  const about = [side === 'ask' ? '매도' : '매수', now && '현재가', ...beyond];
  const text = (
    <>
      {now && <i className={styles.box} />}
      <b>{num(price)}</b>
      <small>{pct(change)}</small>
      <span className="sr-only">{about.filter(Boolean).join(', ')}</span>
    </>
  );
  return (
    <tr data-id={id} data-side={side} aria-rowindex={index}>
      {side === 'ask' ? taken : beside}
      <td className={cx(styles.price, dirClass(change))}>
        {tab === undefined
          ? <span>{text}</span>
          : <button type="button" tabIndex={tab}>{text}</button>}
      </td>
      {side === 'bid' ? taken : beside}
    </tr>
  );
});

/** 그리지 않은 줄들의 자리 */
const Gap = ({ height, side }: { height: number; side: Side }) => (
  <tr aria-hidden data-side={side} style={{ height }}><td /><td /><td /></tr>
);

interface AwayProps {
  label: string;
  price: number | null;
  /** 보이는 줄 가운데 가장 비싼 가격 */
  top: number | undefined;
  prevClose: number | null;
  cell: Side | undefined;
  className: string | undefined;
}

/** 보이는 줄에 없는 고가와 저가. 호가창의 빈 구석에 적는다. 스크롤해서 지나쳤을 수도 있으니 위와 아래의 어느 쪽에 있는지 화살표로 가리킨다 */
const Away = ({ label, price, top, prevClose, cell, className }: AwayProps) => price !== null && cell && (
  <p data-cell={cell} className={className}>
    {label}
    <Icon name={price > (top ?? 0) ? 'chevron-up' : 'chevron-down'} size={12} />
    <b className={dirClass(changeOf(price, prevClose))}>{num(price)}</b>
  </p>
);

/** 호가를 받은 때. 오늘의 것이 아니거나 정규장의 것이 아니면 그것도 말한다: "12월 24일 장 마감 뒤 19:59" */
export function useBookTime(book: Book | null | undefined): string | undefined {
  const { today, short } = useDayName(book ? kst(book.t).day : undefined);
  if (!book) return undefined;
  const part = { pre: '장 시작 전 ', regular: '', after: '장 마감 뒤 ' }[book.session];
  return today ? part + hms(book.t) : `${short} ${part}${hm(book.t)}`;
}
