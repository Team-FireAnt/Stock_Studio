import type { Drawings, Order } from '../api/types';
import { isHex } from '../chart';
import { cx } from '../ui';
import { dealtOn, drawnOn, type Drawn, type Shape } from './drawn';
import styles from './DrawingLegend.module.css';

export interface DrawingLegendProps {
  drawings: Drawings;
  /** 차트에 띄운 종목. 이 종목에 그린 것만 적는다 */
  symbol: string;
  /** 차트에 함께 그린 주문. 주면 매수와 매도 표시도 적는다 */
  orders?: readonly Order[];
  /** 코드의 그 줄로 가기. 없으면 줄 번호만 적는다 */
  onLine?: (line: number) => void;
  /** 다른 곳에서 가리키고 있는 줄 */
  activeLine?: number | null;
  /** 이름표를 가리키는 동안 그 줄을 준다. 벗어나면 null */
  onHoverLine?: (line: number | null) => void;
}

/** 코드가 차트에 그린 것: 차트와 같은 모양의 본보기, 이름, 코드의 줄. 자리가 넓으면 옆으로, 좁으면 아래로 놓인다 */
export function DrawingLegend({ drawings, symbol, orders, onLine, activeLine, onHoverLine }: DrawingLegendProps) {
  // 사고판 자리는 주문 목록에도 있지만 선의 이름은 여기에만 있다. 한 줄만 보이는 곳에서 체결이 생겨도 밀려나지 않게 먼저 적는다
  const items = [...drawnOn(drawings, symbol), ...dealtOn(orders ?? [], symbol)];
  if (!items.length) return <p className={styles.none}>코드가 이 차트에 그린 것이 없어요.</p>;
  return (
    <div className={styles.legend}>
      <ul aria-label="코드가 차트에 그린 것">
        {items.map((item) => {
          const point = item.lines[0] === undefined ? undefined : () => onHoverLine?.(item.lines[0]!);
          const leave = () => onHoverLine?.(null);
          const active = activeLine != null && item.lines.includes(activeLine);
          return (
            <li
              key={item.id} className={cx(styles.item, active && styles.active)}
              onPointerEnter={point} onPointerLeave={leave} onFocus={point} onBlur={leave}
            >
              <Swatch item={item} />
              <span className={styles.name}>{item.name}</span>
              {item.times !== null && <span className={styles.times}>{item.times}번</span>}
              {/* 팀의 결과(api/strategyResult.ts)에는 코드의 줄 번호가 없어 0 이다 */}
              {item.lines.filter((line) => line > 0).map((line) => <Line key={line} line={line} onLine={onLine} />)}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

const WORD: Record<Shape, string> = {
  line: '선', level: '가로 점선', band: '칠한 구간', dot: '점', buy: '위를 가리키는 표시', sell: '아래를 가리키는 표시',
};

/** 차트에 그린 모양을 작게 옮긴 것. 색을 구별하지 못해도 모양과 이름으로 알 수 있다 */
function Swatch({ item: { shape, color } }: { item: Drawn }) {
  const deal = shape === 'buy' || shape === 'sell';
  const ink = color ? { color: isHex(color) ? color : `var(--c-${color}, var(--c-gray))` } : undefined;
  return (
    <span role="img" aria-label={WORD[shape]} className={styles.swatch} style={ink}>
      {deal ? (
        <svg viewBox="0 0 12 10" width="12" height="10">
          <path d={shape === 'buy' ? 'M1.5 8.5 6 1.5l4.5 7z' : 'M1.5 1.5 6 8.5l4.5-7z'} className={styles[shape]} />
        </svg>
      ) : (
        <i className={styles[shape]} />
      )}
    </span>
  );
}

/** "22행". 누르면 코드의 그 줄로 간다 */
function Line({ line, onLine }: { line: number; onLine?: (line: number) => void }) {
  if (!onLine) return <span className={styles.at}>{line}행</span>;
  return (
    <button type="button" className={cx(styles.at, styles.go)} data-tip={`코드 ${line}번째 줄 보기`} onClick={() => onLine(line)}>
      {line}행
    </button>
  );
}
