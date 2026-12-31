import type { GraphMoves, GraphNode, GraphPair } from '../../../api/types';
import { NOT_GIVEN } from '../../../parts/Missing';
import { Help } from '../../../ui';
import { moveLine, RISE_PCT, spanOf } from './coMoves';
import styles from './Moves.module.css';

export interface MovesProps {
  center: GraphNode;
  other: GraphNode;
  /** 잰 방법. 쓸 점수가 아예 없으면 null, 서버가 이 칸을 주지 않으면 undefined */
  moves: GraphMoves | null | undefined;
  /** 이 두 회사의 기록. 아직 재지 않은 짝이면 undefined */
  pair: GraphPair | undefined;
}

/**
 * 두 회사의 주가가 함께 움직였는지 잰 기록(#88). 있었던 일만 보여 주고, 따라 오를 것이라고 말하지 않는다.
 * 비슷한 정도(score)는 그림의 동그라미 크기로만 보여 주고 숫자로는 적지 않는다.
 */
export function Moves({ center, other, moves, pair }: MovesProps) {
  return (
    <section className={styles.moves} aria-label="함께 움직인 기록">
      <h3>
        함께 움직인 기록
        <Help label="함께 움직인 기록 설명" text={`${center.name}의 주가가 ${RISE_PCT}% 이상 오른 날 가운데 ${other.name}도 시장 평균보다 더 오른 날을 셌어요. 전날 종가에서 그날 종가까지의 움직임이에요. 과거 기록이고, 납품 때문이라는 뜻은 아니에요.`} />
      </h3>
      {moves === undefined ? (
        <p className={styles.small}>{NOT_GIVEN}</p>
      ) : moves === null ? (
        <p className={styles.small}>함께 움직였는지 잰 기록이 아직 없어요.</p>
      ) : !pair ? (
        <p className={styles.small}>이달에 새로 알려진 관계라서 아직 재지 않았어요.</p>
      ) : pair.score === null ? (
        <p className={styles.small}>함께 움직이는지 아직 알 수 없어요. 비슷하지 않다는 뜻은 아니에요.</p>
      ) : (
        <>
          <Count {...{ center, other, pair }} days={moves.window_days} />
          <Days {...{ center, moves, pair }} />
        </>
      )}
    </section>
  );
}

/** 몇 일 가운데 몇 일이었는지를 큰 숫자로. 글은 숫자가 무엇인지 알 만큼만 적는다 */
function Count({ center, other, pair, days }: { center: GraphNode; other: GraphNode; pair: GraphPair; days: number }) {
  const line = moveLine(center, other, pair, days);
  const [hit, all] = [pair.hit_days?.length ?? 0, (pair.hit_days?.length ?? 0) + (pair.miss_days?.length ?? 0)];
  if (pair.hit_days === null || pair.miss_days === null || all === 0) return <p className={styles.small}>{line}</p>;
  return (
    <div className={styles.count} role="img" aria-label={`${line} 과거 기록이에요.`}>
      <strong>{Math.round((hit / all) * 100)}<small>%</small></strong>
      <p><b>{all}</b>일 중 <b>{hit}</b>일</p>
      <span>{RISE_PCT}% 이상 오른 날 기준 · 최근 {days}거래일 · 과거 기록</span>
    </div>
  );
}

const [LEFT, RIGHT, AT] = [10, 350, 16];
const time = (day: string) => Date.parse(`${day}T00:00:00Z`);

/** 가운데 회사가 오른 날을 날짜 띠에 찍는다. 맞은 날만 찍으면 늘 같이 오르는 것처럼 보이므로 아닌 날도 다른 모양으로 함께 찍는다 */
function Days({ center, moves, pair }: { center: GraphNode; moves: GraphMoves; pair: GraphPair }) {
  const span = spanOf(moves);
  const { hit_days: hits, miss_days: misses } = pair;
  if (!span || !hits || !misses || hits.length + misses.length === 0) return null;
  const [from, to] = [time(span[0]), time(span[1])];
  const x = (t: number) => LEFT + ((RIGHT - LEFT) * (t - from)) / (to - from || 1);
  const months: { x: number; name: string }[] = [];
  for (const m = new Date(`${span[0].slice(0, 7)}-01T00:00:00Z`); +m <= to; m.setUTCMonth(m.getUTCMonth() + 1)) {
    months.push({ x: x(Math.max(+m, from)), name: `${m.getUTCMonth() + 1}월` });
  }
  return (
    <div>
      <svg
        className={styles.days} viewBox="0 0 360 50" role="img"
        aria-label={`${center.name}의 주가가 ${RISE_PCT}% 이상 오른 날: 함께 오른 날 ${hits.length}일, 아닌 날 ${misses.length}일`}
      >
        <line className={styles.axis} x1={LEFT} x2={RIGHT} y1={AT} y2={AT} />
        {months.map((m) => (
          <g key={m.name}>
            <line className={styles.axis} x1={m.x} x2={m.x} y1={AT + 10} y2={AT + 15} />
            <text className={styles.month} x={m.x + 3} y={AT + 28}>{m.name}</text>
          </g>
        ))}
        {misses.map((day) => {
          const at = x(time(day));
          return <path key={day} className={styles.miss} d={`M${at - 3.5} ${AT - 3.5}l7 7m0-7l-7 7`}><title>{`${day} 함께 오르지 않음`}</title></path>;
        })}
        {hits.map((day) => <circle key={day} className={styles.hit} cx={x(time(day))} cy={AT} r={4}><title>{`${day} 함께 오름`}</title></circle>)}
      </svg>
      <p className={styles.small}>● 함께 오른 날&emsp;✕ 아닌 날</p>
    </div>
  );
}
