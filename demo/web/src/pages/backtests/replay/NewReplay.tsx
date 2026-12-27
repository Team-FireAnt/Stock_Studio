import { useState } from 'react';
import { useSearchParams } from 'react-router';
import { ApiError } from '../../../api/client';
import type { Status, StockRef, Strategy } from '../../../api/types';
import { useCompile } from '../../../editor/useCompile';
import { whyOff } from '../../../parts/lamps';
import { Unopened } from '../../../parts/Missing';
import { pickStock } from '../../../state/search';
import { useStatus } from '../../../state/status';
import { useStrategyList } from '../../../state/strategies';
import { Button, ButtonLink, Empty, ErrorBox, Loaded, Page, Panel, Select, Skeleton } from '../../../ui';
import { BacktestTabs } from '../BacktestTabs';
import styles from './Form.module.css';
import { PastReplays } from './PastReplays';
import { ReplayForm } from './ReplayForm';
import { useStart } from './useStart';

/** 새로 재생하는 화면. 다른 화면에서 ?strategy=번호 로 오면 그 전략을 골라 둔다 */
export function NewReplay() {
  const asked = Number(useSearchParams()[0].get('strategy')) || null;
  const [picked, setPicked] = useState<number | null>(null);
  const status = useStatus();
  const strategies = useStrategyList();
  return (
    <Page title="백테스트" sub="지난 하루를 시간 순서대로 다시 보면서, 전략이 언제 무엇을 판단하는지 봐요.">
      <BacktestTabs replay />
      <div className={styles.page}>
        <Panel aria-label="새로 재생">
          <Loaded from={strategies} skeleton={<Skeleton height={560} />}>
            {(list) => {
              const strategy =
                list.find((s) => s.id === (picked ?? asked))
                ?? list.find((s) => s.ok && !s.chart_only && !s.needs_stock) ?? list[0];
              if (!strategy) {
                return (
                  <Empty
                    title="아직 전략이 없어요" text="전략을 만들면 지난 하루에서 돌려 볼 수 있어요."
                    action={<ButtonLink to="/strategies" kind="primary">전략 만들기</ButtonLink>}
                  />
                );
              }
              return (
                <>
                  <Select
                    label="돌릴 전략" hideLabel className={styles.strategy}
                    value={String(strategy.id)} onChange={(id) => setPicked(Number(id))}
                    options={list.map(({ id, name, chart_only }) => ({
                      value: String(id), label: chart_only ? `${name} (매매 없음)` : name,
                    }))}
                  />
                  {status && <Setup key={strategy.id} strategy={strategy} status={status} />}
                </>
              );
            }}
          </Loaded>
        </Panel>
        <PastReplays className={styles.past} />
      </div>
    </Page>
  );
}

/** 셋까지는 이름을 다 적고, 더 많으면 나머지를 센다 */
const listOf = (stocks: readonly StockRef[]) =>
  stocks.length > 3 ? `${stocks[0]!.name} 외 ${stocks.length - 1}개` : stocks.map((s) => s.name).join(', ');

/** 고른 전략이 어떤 종목을 보는지 알아낸 뒤, 어느 하루를 어떻게 볼지 정하는 칸을 보여 준다 */
function Setup({ strategy, status }: { strategy: Strategy; status: Status }) {
  const [picked, setPicked] = useState<StockRef | null>(null);
  const [refused, setRefused] = useState<string | null>(null);
  const { result, error, retry } = useCompile(strategy.source, picked?.symbol);
  const { start, busy } = useStart((e) => setRefused(e instanceof ApiError ? e.message : String(e)));

  const why = whyOff(strategy);
  if (why) {
    return (
      <Empty
        icon="warning" title={why} text="전략을 먼저 채우거나 고치면 재생할 수 있어요."
        action={<ButtonLink to={`/strategies/${strategy.id}`}>전략 고치러 가기</ButtonLink>}
      />
    );
  }
  if (error) return <ErrorBox error={error} onRetry={retry} />;
  if (!result) return <Skeleton height={500} className={styles.wait} />;

  const pick = async () => setPicked((await pickStock('어느 종목으로 돌릴까요?')) ?? picked);
  if (!result.ok) {
    return (
      <Empty
        title="종목을 정하지 않은 전략이에요" text="차트에 띄운 종목에 쓰는 코드라서, 돌릴 종목을 골라야 해요."
        action={<Button kind="primary" icon="search" onClick={pick}>종목 고르기</Button>}
      />
    );
  }

  if (status.days.length === 0) return <Unopened />;

  const watch = result.symbols.filter((s) => s.role === 'watch');
  const trade = result.symbols.filter((s) => s.role === 'trade');
  return (
    <>
      <p className={styles.stocks}>
        {watch.length > 0 && <span>조건을 보는 종목 <b>{listOf(watch)}</b></span>}
        {trade.length > 0 && <span>사고파는 종목 <b>{listOf(trade)}</b></span>}
        {picked && <Button size="s" onClick={pick}>다른 종목 고르기</Button>}
      </p>
      <ReplayForm
        status={status} stock={watch[0] ?? trade[0]!} busy={busy}
        onStart={(how) => {
          setRefused(null);
          void start({ strategy_id: strategy.id, symbol: picked?.symbol, ...how });
        }}
      />
      {refused && <p role="alert" className={styles.refused}>{refused}</p>}
    </>
  );
}
