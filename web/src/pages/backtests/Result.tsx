import { useMemo, useState, type ReactNode } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import type { ApiError } from '../../api/client';
import type { Backtest, BacktestRequest, BacktestRow, Strategy, Trade } from '../../api/types';
import { Button, ButtonLink, ErrorBox, IconButton, Panel } from '../../ui';
import s from './Backtests.module.css';
import { CodeDialog } from './CodeDialog';
import { rivalsOf } from './compare';
import { ComparePanel } from './ComparePanel';
import { axisOf, pointsOf } from './curve';
import { DeleteDialog } from './DeleteDialog';
import { EquityPanel, EquitySkeleton } from './EquityPanel';
import { worstOf } from './filter';
import { NoTrades } from './NoTrades';
import { RunButton } from './RunButton';
import { Summary } from './Summary';
import { LeaderChart, useFrame } from './TradeChart';
import { TradesPanel } from './TradesPanel';

export interface ResultProps {
  /** 아직 읽지 못했으면 undefined */
  backtest: Backtest | undefined;
  rows: readonly BacktestRow[];
  strategies: readonly Strategy[] | undefined;
  /** 새로 돌리고 그 결과로 옮겨 간다 */
  onRun: (request: BacktestRequest) => Promise<unknown>;
  onDeleted: () => void;
  /** 저장된 시세 전체. 그보다 짧게 돌렸을 때만 준다 */
  whole?: Pick<BacktestRequest, 'from' | 'to'>;
}

/** 백테스트 하나의 결과. 도는 동안에도 같은 자리를 잡아 둔다 */
export function Result({ backtest, rows, strategies, onRun, whole, onDeleted }: ResultProps) {
  const [open, setOpen] = useState<'code' | 'delete' | null>(null);
  const close = () => setOpen(null);
  const actions = backtest && (
    <>
      <Button size="s" onClick={() => setOpen('code')}>돌린 코드</Button>
      <IconButton size="s" icon="trash" label="결과 지우기" onClick={() => setOpen('delete')} />
      <CodeDialog
        backtest={backtest} current={strategies?.find((x) => x.id === backtest.strategy_id)?.source}
        open={open === 'code'} onClose={close}
      />
      <DeleteDialog
        backtest={backtest} open={open === 'delete'} onClose={close}
        onDeleted={() => {
          close();
          onDeleted();
        }}
      />
    </>
  );
  if (backtest?.status === 'failed') {
    return (
      <Panel title={backtest.name} actions={actions}>
        <ErrorBox error={backtest.error} />
        <p className={s.middle}>
          <RunButton kind="primary" onRun={() => onRun(backtest.request)}>같은 설정으로 다시 돌리기</RunButton>
        </p>
      </Panel>
    );
  }
  if (!backtest?.result) {
    return (
      <>
        <Summary backtest={backtest} actions={actions} />
        <EquitySkeleton />
      </>
    );
  }
  return <Done key={backtest.id} {...{ backtest, rows, onRun, whole, actions }} result={backtest.result} />;
}

type DoneProps = Pick<ResultProps, 'rows' | 'onRun' | 'whole'> & {
  backtest: Backtest; result: NonNullable<Backtest['result']>; actions: ReactNode;
};

function Done({ backtest, result, rows, onRun, whole, actions }: DoneProps) {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const { trades } = result;
  const { cash } = backtest.request;
  const frame = useFrame(result);
  // 기준 종목을 쓴 전략이면 그 종목의 차트를 종목 차트 위에 둔다
  const leader = result.symbols.find((x) => x.symbol === backtest.request.leader);

  const { axis, points } = useMemo(() => {
    const made = axisOf(result.equity);
    return { axis: made, points: pointsOf(result, cash, made) };
  }, [result, cash]);
  const rivals = useMemo(() => rivalsOf(rows, backtest), [rows, backtest]);

  const loser = worstOf(trades);
  const chosen = trades.find((t) => t.no === Number(params.get('trade'))) ?? loser ?? trades[0];
  const put = (key: string, value: number) =>
    setParams((now) => {
      now.set(key, String(value));
      return now;
    }, { replace: true, preventScrollReset: true });
  const select = (trade: Trade) => put('trade', trade.no);

  return (
    <>
      <Summary
        backtest={backtest} actions={actions}
        next={loser && (
          <Button size="s" onClick={() => navigate(`/backtests/${backtest.id}/debug/${loser.no}`)}>
            가장 크게 잃은 거래 디버깅
          </Button>
        )}
      />
      {chosen ? (
        <>
          <EquityPanel {...{ axis, points, trades, cash }} barMinutes={Number.parseInt(frame.tf) || undefined} mdd={result.summary} selected={chosen.no} onSelect={select} />
          {leader && leader.symbol !== chosen.symbol && (
            <Panel title="기준 종목 차트" sub="전략이 값을 본 종목의 주가" flush>
              <LeaderChart result={result} leader={leader} trade={chosen} tf={frame.tf} />
            </Panel>
          )}
          <TradesPanel {...{ backtest, result, frame }} selected={chosen} onSelect={select} />
        </>
      ) : (
        <NoTrades {...{ backtest, result }} onWiden={whole && (() => onRun({ ...backtest.request, ...whole }))} />
      )}
      <ComparePanel
        {...{ backtest, result, rivals }} picked={Number(params.get('vs')) || null} onPick={(id) => put('vs', id)}
      />
    </>
  );
}

/** 주소의 백테스트를 열지 못했을 때. 지운 것은 다시 시도해도 없다 */
export const Missing = ({ error, onRetry }: { error: ApiError; onRetry: () => void }) => (
  <Panel>
    <ErrorBox error={error} onRetry={error.status === 404 ? undefined : onRetry} />
    <p className={s.middle}><ButtonLink to="/backtests" kind="quiet">다른 결과 보기</ButtonLink></p>
  </Panel>
);
