import type { ReactNode } from 'react';
import type { Backtest } from '../../api/types';
import { longDay, NONE, num, pct, share, signedWon, won } from '../../format';
import { slippageOf } from '../../parts/orders';
import { dirClass, Meter, Panel, Skeleton, Stat } from '../../ui';
import { fallText } from './curve';
import s from './Summary.module.css';

export interface SummaryProps {
  /** 아직 읽지 못했으면 undefined. 자리는 그대로 잡아 둔다 */
  backtest: Backtest | undefined;
  actions?: ReactNode;
  /** 한 줄 요약 옆의 버튼 */
  next?: ReactNode;
}

/** 백테스트의 숫자들. 도는 동안에도 같은 자리에 같은 크기로 있어서, 결과가 나와도 화면이 움직이지 않는다 */
export function Summary({ backtest, actions, next }: SummaryProps) {
  const result = backtest?.result;
  const n = result?.summary;
  const sold = result && slippageOf(result.orders.filter((o) => o.side === 'sell'));
  const held = result?.trades.filter((t) => t.exit === 'open') ?? [];
  const open = held.reduce((sum, t) => sum + t.pnl, 0);
  const big = (value: ReactNode) => (n ? value : <Skeleton width={120} height={28} className={s.wait} />);
  const small = (value: ReactNode) => (n ? value : <Skeleton width={64} height={16} className={s.wait} />);
  const sub = (text: string | undefined) => text ?? <Skeleton width={110} height={12} className={s.wait} />;
  return (
    <Panel title={backtest?.name ?? '백테스트 결과'} sub={backtest && <Request of={backtest} />} actions={actions}>
      <div className={s.main}>
        <Stat size="l" label="수익률">{big(<span className={dirClass(n?.return_pct)}>{pct(n?.return_pct)}</span>)}</Stat>
        <Stat
          size="l" label="손익"
          sub={sub(n && (held.length ? `안 판 종목 ${signedWon(open)} 포함` : '수수료와 세금을 뺀 금액'))}
          help="수수료와 세금을 뺀 금액이에요. 마지막까지 팔지 않은 종목은 마지막 가격에 판 것으로 셈해요"
        >
          {big(<span className={dirClass(n?.pnl)}>{signedWon(n?.pnl)}</span>)}
        </Stat>
        <Stat
          size="l" label="이긴 비율" sub={sub(n && (n.trades ? `${num(n.trades)}번 가운데 ${num(n.wins)}번` : '끝난 거래 없음'))}
          help="판 거래 가운데 수수료와 세금을 빼고도 번 거래의 비율이에요"
        >
          {big(share(n?.win_rate_pct))}
        </Stat>
        <Stat
          size="l" label="최대 낙폭" sub={sub(n && fallText(n))}
          help="총 평가 금액이 가장 높았던 때에서 가장 많이 내려온 폭이에요"
        >
          {big(pct(n?.mdd_pct))}
        </Stat>
      </div>

      {backtest?.status === 'running' ? (
        <Meter
          className={s.line} value={backtest.progress} max={1}
          label={backtest.stage === 'receiving' ? '결과를 받고 있어요' : '서버가 지난 시세로 계산하고 있어요'}
          text={backtest.stage === 'receiving' ? `${Math.round(backtest.progress * 100)}%` : `${Math.max(0, Math.round(Date.now() / 1_000 - backtest.created))}초`}
        />
      ) : (
        <div className={s.line}>
          {result ? <p><Line text={result.line} /></p> : <Skeleton width="60%" height={20} />}
          {next}
        </div>
      )}

      <div className={s.more}>
        <ul className={s.facts}>
          {result ? result.facts.map((text) => <li key={text}>{text}</li>)
            : [70, 55, 80, 45].map((w) => <li key={w}><Skeleton width={`${w}%`} height={14} /></li>)}
        </ul>
        <div className={s.notes}>
          <h3>숫자를 읽기 전에</h3>
          <ul>
            <li>지난 시세로 계산한 과거 기록이에요. 앞으로의 수익을 뜻하지 않아요.</li>
            {result?.notes.map((text) => <li key={text}>{text}</li>)}
          </ul>
        </div>
      </div>

      <div className={s.side}>
        <Stat size="s" label="수수료와 세금" sub={sub(n && `수수료 ${num(n.fees)} · 세금 ${num(n.taxes)}`)}>
          {small(won(n && n.fees + n.taxes))}
        </Stat>
        <Stat
          size="s" label="슬리피지" sub={sub(n && (sold ? `팔 때는 ${pct(sold.pct)}` : '판 주문 없음'))}
          help="신호가 난 가격보다 평균 얼마나 비싸게 샀는지예요. 팔 때는 팔기로 한 순간의 가격과 견줘요"
        >
          {small(pct(n?.slippage_pct))}
        </Stat>
        <Stat size="s" label="손익비" help="번 돈을 잃은 돈으로 나눈 값이에요. 1보다 크면 번 돈이 더 많아요">
          {small(n?.profit_factor?.toFixed(2) ?? NONE)}
        </Stat>
        <Stat size="s" label="번 거래 평균">
          {small(<span className={dirClass(n?.avg_win_pct)}>{pct(n?.avg_win_pct)}</span>)}
        </Stat>
        <Stat size="s" label="잃은 거래 평균">
          {small(<span className={dirClass(n?.avg_loss_pct)}>{pct(n?.avg_loss_pct)}</span>)}
        </Stat>
        <Stat size="s" label="막힌 매수" help="거래 헌법이나 전략의 안전장치에 걸려 사지 않은 주문이에요">
          {small(n && `${num(n.blocked)}번`)}
        </Stat>
      </div>
    </Panel>
  );
}

/** 무엇을 돌렸는지 한 줄로 */
function Request({ of: { request: r, result } }: { of: Backtest }) {
  const picked = r.symbols ?? [];
  const first = result?.symbols.find((x) => x.symbol === picked[0])?.name ?? picked[0];
  const stock = first && (picked.length > 1 ? `${first} 외 ${picked.length - 1}종목` : first);
  const period = r.from === r.to ? longDay(r.from) : `${longDay(r.from)} ~ ${longDay(r.to)}`;
  const days = result && `거래일 ${result.summary.days}일`;
  return <>{[stock, period, days, `${won(r.cash)}으로 시작`, `수수료 ${r.fee_pct}%`, `세금 ${r.tax_pct}%`].filter(Boolean).join(' · ')}</>;
}

/** 한 줄 요약에서 거래 횟수만 다른 색으로 적는다 */
function Line({ text }: { text: string }) {
  const found = /^(.*?)([\d,]+번)( 거래했어요\.)$/.exec(text);
  return found ? <>{found[1]}<b className={s.trades}>{found[2]}</b>{found[3]}</> : text;
}
