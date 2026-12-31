import { Suspense, useEffect, useRef } from 'react';
import type { DebugSession, Graph, Order } from '../../api/types';
import { hm } from '../../format';
import { slippageOf } from '../../parts/orders';
import { OrderTable } from '../../parts/OrderTable';
import { lazyFile } from '../../shell/lazyFile';
import { useHas } from '../../state/status';
import { Empty, Icon, Panel, Skeleton, Tabs } from '../../ui';
import s from './Details.module.css';
import { boughtWords, ordersBy, soldWords } from './frames';
import { Relations } from './Relations';
import type { Paused } from './usePaused';

/** 편집기는 무거워서 코드를 열 때 불러온다 */
const CodeEditor = lazyFile(async () => ({ default: (await import('../../editor/CodeEditor')).CodeEditor }));

export type Tab = 'orders' | 'facts' | 'graph' | 'code';

export interface DetailsProps {
  session: DebugSession;
  /** 멈춘 장의 번호 */
  at: number;
  tab: Tab;
  onTab: (tab: Tab) => void;
  /** 코드에서 가리킬 줄 */
  line: number | null;
  onLine: (line: number) => void;
  graph: Paused<Graph>;
  /** 코드의 줄을 눌러 볼 때마다 새로 온다. 이 상자가 창 아래에 있으면 누른 줄이 보이지 않아서 여기까지 움직인다 */
  asked: object | null;
}

/** 주문, 함께 있던 일, 관계, 코드. 모두 멈춘 시각까지 알 수 있었던 것만 나온다 */
export function Details({ session, at, tab, onTab, line, onLine, graph, asked }: DetailsProps) {
  const { frames, orders, findings, start, source } = session;
  const seen = ordersBy(orders, frames, at);
  const bought = at > start; // 살 때의 사실은 산 뒤에 알 수 있다
  const known = useHas('index'); // 지수와 뉴스가 없는 파일이면 "없었다"가 아니라 "모른다"이다
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    if (asked) panel.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [asked]);
  return (
    <Panel ref={panel} flush aria-label="자세히 보기" className={s.panel}>
      <Tabs
        label="자세히 볼 것" value={tab} onChange={onTab} className={s.tabs}
        tabs={[
          { value: 'orders', label: '주문·체결', count: seen.length },
          { value: 'facts', label: '함께 있던 일', count: bought && (known || findings.length) ? findings.length : undefined },
          { value: 'graph', label: '지식 그래프' },
          { value: 'code', label: '코드' },
        ]}
      >
        <div className={s.body}>
          {tab === 'orders' && <Orders session={session} orders={seen} onLine={onLine} />}
          {tab === 'facts' && <Facts findings={bought ? findings : null} known={known} />}
          {tab === 'graph' && <Relations from={graph} />}
          {tab === 'code' && (
            <div className={s.code}>
              <Suspense fallback={<Skeleton height="100%" />}>
                <CodeEditor source={source} readOnly cursorLine={line} />
              </Suspense>
            </div>
          )}
        </div>
      </Tabs>
    </Panel>
  );
}

function Orders({ session: { trade, frames, start }, orders, onLine }: {
  session: DebugSession; orders: Order[]; onLine: (line: number) => void;
}) {
  if (orders.length === 0) {
    return <Empty title="아직 주문이 없어요" text={`${hm(frames[start]!.t)}에 첫 주문을 내요.`} />;
  }
  const buy = orders.find((o) => o.side === 'buy' && o.filled > 0);
  const sold = orders.some((o) => o.side === 'sell' && o.fills.some((f) => f.t === trade.sell_t)); // 다 팔았는지
  return (
    <>
      <OrderTable orders={orders} onLine={onLine} />
      <div className={s.words}>
        {sold && <p>{soldWords(trade, slippageOf(orders.filter((o) => o.side === 'sell'))?.signal ?? null)}</p>}
        {buy && trade.signal_price > 0 && <p>{boughtWords(trade, [])}주문을 낸 다음 봉의 시가에 샀어요.</p>}
      </div>
    </>
  );
}

function Facts({ findings, known }: { findings: DebugSession['findings'] | null; known: boolean }) {
  if (!findings) return <Empty title="산 뒤에 볼 수 있어요" text="산 때로 가면, 전략 조건에는 없지만 그때 함께 있던 사실을 보여 줘요." />;
  if (findings.length === 0 && !known) return <Empty title="그때 시장이 어땠는지는 알 수 없어요" text="지수와 뉴스는 시세 서버가 아직 주지 않아요." />;
  if (findings.length === 0) return <Empty title="따로 적을 사실이 없었어요" />;
  return (
    <div className={s.facts}>
      <p>전략 조건에는 없지만 살 때 함께 있던 일이에요. 이것 때문에 벌거나 잃었다는 뜻은 아니에요.</p>
      <ul>
        {findings.map(({ text, tone }) => (
          <li key={text}><Icon name={tone === 'warn' ? 'warning' : 'info'} size={18} />{text}</li>
        ))}
      </ul>
    </div>
  );
}
