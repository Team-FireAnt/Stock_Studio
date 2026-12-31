import type { DebugSession } from '../../api/types';
import { hm, md, mdhm } from '../../format';
import s from './Moments.module.css';

type Moment = DebugSession['moments'][number];

/** 아직 오지 않은 때의 이름과, 거기 가면 알게 될 것. 결과를 미리 말하지 않는다 */
const AHEAD: Record<Moment['kind'], [name: string, ask: string]> = {
  before: ['매수 직전', '무엇을 보고 샀는지'],
  buy: ['매수', '얼마에 샀는지'],
  market: ['그때 시장', '시장은 어땠는지'],
  sell: ['매도', '어떻게 끝났는지'],
};

export interface MomentsProps {
  session: DebugSession;
  at: number;
  onGo: (frame: number) => void;
}

/** 거래의 줄거리. 누르면 그때로 간다 */
export function Moments({ session: { moments, frames }, at, onGo }: MomentsProps) {
  const manyDays = md(frames[0]!.t) !== md(frames.at(-1)!.t);
  return (
    <ol className={s.list}>
      {moments.map((m, i) => {
        const [name, ask] = AHEAD[m.kind];
        const come = m.frame <= at;
        const title = come ? m.title : `${manyDays ? mdhm(m.t) : hm(m.t)} ${m.kind === 'sell' && m.title === '기간의 마지막' ? m.title : name}`;
        return (
          <li key={m.kind}>
            <button
              type="button" data-come={come || undefined} aria-current={m.frame === at ? 'step' : undefined}
              onClick={() => onGo(m.frame)}
            >
              <i aria-hidden>{i + 1}</i>
              <b>{title}</b>
              <span>{come ? m.detail : ask}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
