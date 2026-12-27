import { useEffect, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router';
import { api, useApi, type ApiState } from '../api/client';
import type { Backtest, BacktestRequest, BacktestRow } from '../api/types';
import { useFocusMain } from '../parts/useFocusMain';
import { useStatus } from '../state/status';
import { useStrategyList } from '../state/strategies';
import { useTitle } from '../state/title';
import { toastError } from '../state/toast';
import { cx, Empty, Page, Panel } from '../ui';
import s from './backtests/Backtests.module.css';
import { BacktestTabs } from './backtests/BacktestTabs';
import { endingOf, follow, NOTHING } from './backtests/ending';
import { History } from './backtests/History';
import { Missing, Result } from './backtests/Result';
import { firstSettings, quickRange, settingsOf, type Settings } from './backtests/settings';
import { SettingsPanel } from './backtests/SettingsPanel';

/** 도는 동안 결과를 다시 읽는 간격 */
const POLL_MS = 500;

/** 답이 온 뒤에 다음 것을 부탁한다. 서버가 바빠서 답이 늦어도 앞의 부탁을 스스로 끊지 않는다 */
function usePolling<T>({ data, error, reload }: ApiState<T>, on: boolean) {
  useEffect(() => {
    if (!on) return;
    const timer = setTimeout(reload, POLL_MS);
    return () => clearTimeout(timer);
  }, [on, data, error, reload]);
}

export default function Backtests() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const focusMain = useFocusMain();
  const days = useStatus()?.days;
  const strategies = useStrategyList();
  const rows = useApi<BacktestRow[]>('/backtests');
  const opened = useApi<Backtest>(id ? `/backtests/${id}` : null);
  const backtest = opened.data;
  const running = backtest?.status === 'running';
  useTitle(backtest && `${backtest.name} 백테스트`);

  usePolling(opened, running);
  // 시작하거나 끝나면 지난 백테스트의 목록도 달라진다. 다른 것을 보는 동안 도는 것도 있다
  const { reload: reloadRows } = rows;
  const stage = backtest && `${backtest.id} ${backtest.status}`;
  useEffect(() => {
    if (stage) reloadRows();
  }, [stage, reloadRows]);
  usePolling(rows, rows.data?.some((r) => r.status === 'running') ?? false);
  // 열어 둔 백테스트는 결과 쪽과 같은 때의 값을 보여 준다
  const listed = rows.data?.map((row) => {
    if (row.id !== backtest?.id) return row;
    const { status, progress, result } = backtest;
    return { ...row, status, progress, summary: result?.summary ?? null };
  });

  // 결과를 열면 그 결과를 낸 설정을 칸에 채운다. 고쳐서 바로 다시 돌릴 수 있다
  const [typed, setTyped] = useState<{ of: number | undefined; settings: Settings } | null>(null);
  if (backtest && typed?.of !== backtest.id) setTyped({ of: backtest.id, settings: settingsOf(backtest.request) });
  const asked = Number(params.get('strategy')) || null;
  const settings = typed?.settings ?? firstSettings(strategies.data ?? [], days ?? [], asked);
  const change = (next: Settings) => setTyped({ of: backtest?.id, settings: next });

  const [following, setFollowing] = useState(NOTHING);
  const followed = follow(following, id ? Number(id) : null, backtest);
  if (followed !== following) setFollowing(followed);

  const show = (made: Backtest) => {
    setFollowing({ waiting: made.id, ended: null });
    navigate(`/backtests/${made.id}`);
  };
  const run = (request: BacktestRequest) => api.post<Backtest>('/backtests', request).then(show, toastError);
  const all = days && quickRange(days, 'all');
  const shorter = all && backtest && (backtest.request.from > all.from || backtest.request.to < all.to);

  return (
    <Page title="백테스트" sub="지난 시세로 전략을 처음부터 다시 돌려요.">
      <BacktestTabs />
      <div className={s.layout}>
        <div className={s.side}>
          <SettingsPanel {...{ strategies, days, settings, running }} onChange={change} onStarted={show} />
          <History rows={{ ...rows, data: listed }} current={backtest?.id ?? null} />
        </div>
        <div className={cx(s.main, id && s.opened)}>
          {!id ? (
            <Panel>
              <Empty
                icon="chart" title="아직 연 결과가 없어요"
                text="전략과 기간을 고르고 백테스트를 실행하거나, 지난 백테스트를 골라 다시 볼 수 있어요."
              />
            </Panel>
          ) : opened.error && !backtest ? (
            <Missing error={opened.error} onRetry={opened.reload} />
          ) : (
            <Result
              backtest={backtest} rows={rows.data ?? []} strategies={strategies.data} onRun={run}
              whole={shorter ? all : undefined}
              onDeleted={() => {
                rows.set((list) => list?.filter((r) => r.id !== backtest?.id));
                navigate('/backtests');
                focusMain();
              }}
            />
          )}
        </div>
      </div>
      <p role="status" className="sr-only">
        {backtest && backtest.id === followed.ended && endingOf(backtest)}
      </p>
    </Page>
  );
}
