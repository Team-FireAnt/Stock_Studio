import type { DebugFrame, DebugSession } from '../../api/types';
import { hms } from '../../format';
import { Lights } from '../../parts/Lights';
import { Panel } from '../../ui';
import s from './Conditions.module.css';
import { doneAt, ordersAt } from './frames';

export interface ConditionsProps {
  session: DebugSession;
  frame: DebugFrame;
  onLine: (line: number) => void;
}

/** 이 봉이 닫혔을 때 켜진 조건과, 그것을 보고 전략이 한 일 */
export function Conditions({ session, frame, onLine }: ConditionsProps) {
  const { watches, orders } = session;
  // 주문을 냈다는 말은 결정과 겹치고, 가격은 주문 내역에 있다
  const done = doneAt(frame, session).filter((e) => e.kind !== 'order');
  const on = frame.lights.filter((l) => l.state).length;
  const buying = ordersAt(orders, frame).some((o) => o.side === 'buy' && o.t >= frame.t);
  return (
    <Panel
      title="조건별 결과" sub={watches.length > 0 && `${watches.length}개 가운데 ${on}개 켜짐`} flush
      className={s.panel}
    >
      <div className={s.lights}>
        <Lights watches={watches} lights={frame.lights} onLine={onLine} />
      </div>
      <div className={s.done} aria-live="polite">
        {done.length === 0 && <p className={s.quiet}>이 봉에서는 사거나 팔지 않았어요.</p>}
        {done.map((e) => <p key={e.seq}><time>{hms(e.t)}</time>{e.when && <small> {e.when}</small>} {e.text}</p>)}
        {buying && on < watches.length && <p className={s.quiet}>꺼진 조건은 조금 전에 켜졌거나, 없어도 되는 조건이에요.</p>}
      </div>
    </Panel>
  );
}
