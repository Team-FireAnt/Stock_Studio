import type { Epoch, Light, WatchSpec } from '../api/types';
import { hm } from '../format';
import { cx, Empty, Icon, Lamp } from '../ui';
import styles from './Lights.module.css';

type LightNow = Omit<Light, 'since'> & { since?: Epoch | null };

export interface LightsProps {
  /** 조건의 문장. 이 순서대로 늘어놓는다 */
  watches: readonly WatchSpec[];
  /** 조건마다의 지금 상태. 디버거의 장면에는 언제부터인지(since)가 없다 */
  lights: readonly LightNow[];
  /** 주면 조건을 눌러 코드의 그 줄로 간다 */
  onLine?: (line: number) => void;
}

const wordOf = (state: boolean | null) => (state === null ? '아직 값이 없음' : state ? '켜짐' : '꺼짐');

/** 서버가 값을 구하지 못했을 때 적는 말. 바로 앞의 "아직 값이 없음"과 겹친다 */
const NO_VALUE = '값 없음';

/** 조건별 신호등. 색을 못 알아봐도 모양과 낱말로 알 수 있다 */
export function Lights({ watches, lights, onLine }: LightsProps) {
  if (watches.length === 0) return <Empty title="지켜보는 조건이 없는 전략이에요" />;
  const byId = new Map(lights.map((l) => [l.id, l]));
  return (
    <ul className={styles.list}>
      {watches.map(({ id, text, line }) => {
        const light: LightNow = byId.get(id) ?? { id, state: null, value: '', members: [] };
        return (
          <li key={id} className={cx(styles.row, light.state && styles.lit)}>
            <Lamp state={light.state} />
            <div className={styles.what}>
              {onLine ? (
                <button type="button" data-tip={`코드 ${line}번째 줄 보기`} onClick={() => onLine(line)}>{text}</button>
              ) : (
                text
              )}
            </div>
            {light.since != null && <span className={styles.since}>{hm(light.since)}부터</span>}
            <p className={styles.state}>
              <b>{wordOf(light.state)}</b> {light.value === NO_VALUE ? null : light.value}
            </p>
            {light.members.length > 0 && <Members members={light.members} />}
          </li>
        );
      })}
    </ul>
  );
}

/** 종목마다 보는 조건. 접혀 있을 때는 켜진 종목의 이름만 보인다 */
function Members({ members }: Pick<Light, 'members'>) {
  const on = members.filter((m) => m.state);
  const rest = members.filter((m) => !m.state);
  return (
    <details className={styles.members}>
      <summary>
        <span className="ellipsis">{on.length ? on.map((m) => m.name).join(', ') : '종목별로 보기'}</span>
        <Icon name="chevron-down" size={16} />
      </summary>
      <ul>
        {[...on, ...rest].map((m) => (
          <li key={m.symbol}>
            <Lamp state={m.state} small />
            <span>{m.name}</span>
            <span className="sr-only">{wordOf(m.state)}</span>
            <span className={styles.memberValue}>{m.value}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
