import { useSearchParams } from 'react-router';
import { useApi } from '../../api/client';
import type { DailyRow, Flow, StockDetail } from '../../api/types';
import { hms, kstEpoch, longDay, num, short } from '../../format';
import { MinuteList } from '../../parts/MinuteList';
import { Missing, Unopened } from '../../parts/Missing';
import { useToday } from '../../state/day';
import { useHas, useStatus, useUnopened } from '../../state/status';
import { Change, cx, dirClass, IconButton, Loaded, Panel, Select, Skeleton, Table, Td, Th } from '../../ui';
import { liveDaily } from './flow';
import styles from './FlowTab.module.css';
import { PriceBands } from './PricesPanel';
import { Split } from './Split';
import { Strength } from './StrengthPanel';
import { FLOW_EVERY } from './useFlow';

/** 거래 현황 탭. 저장된 날 가운데 하루를 골라 본다. 고른 날은 주소에 남는다 */
export function FlowTab({ stock }: { stock: StockDetail }) {
  const status = useStatus();
  const [query, setQuery] = useSearchParams();
  const days = status?.days ?? [];
  const latest = status?.day;
  const today = useToday();
  const asked = query.get('day');
  const day = asked && days.includes(asked) ? asked : latest; // 저장되지 않은 날의 주소로 오면 마지막 거래일을 보여 준다
  const unopened = useUnopened();
  const flow = useApi<Flow>(day && !unopened ? `/stocks/${stock.symbol}/flow?day=${day}` : null, {
    every: day === latest ? FLOW_EVERY : undefined,
  });
  const pick = (next: string) => setQuery(next === latest ? {} : { day: next }, { replace: true });
  const at = day ? days.indexOf(day) : -1;
  const known = useHas('trades');

  if (unopened) return <Unopened />;
  return (
    <>
      <div className={styles.head}>
        <div className={styles.days}>
          <IconButton
            icon="chevron-left" size="s" label="앞 거래일" blocked={at <= 0} onClick={() => pick(days[at - 1]!)}
          />
          <Select
            label="날짜" hideLabel size="s" className={styles.day} value={day ?? ''} onChange={pick}
            options={days.toReversed().map((d) => ({ value: d, label: d === today ? `${longDay(d)} 오늘` : longDay(d) }))}
          />
          <IconButton
            icon="chevron-right" size="s" label="다음 거래일" blocked={at < 0 || at === days.length - 1}
            onClick={() => pick(days[at + 1]!)}
          />
        </div>
        <p>{known ? '수집한 체결로 계산했어요. 외국인·기관 같은 투자자별 매매는 모으지 않아요.' : '파일의 1분봉으로 계산했어요.'}</p>
      </div>
      <Loaded from={flow} skeleton={<Bones />}>
        {(f) => (known
          ? <Day flow={f} stock={stock} pick={pick} />
          : <DayOfBars flow={f} stock={stock} pick={pick} over={day !== latest} />)}
      </Loaded>
    </>
  );
}

interface DayProps {
  flow: Flow;
  stock: StockDetail;
  pick: (day: string) => void;
}

/** 1분봉만 있는 하루. 체결로 셈하는 것은 빼고, 1분마다의 가격과 거래량을 보여 준다. over 는 마지막 거래일이 아닌지 */
const DayOfBars = ({ flow: f, stock, pick, over }: DayProps & { over: boolean }) => (
  <div className={cx(styles.grid, styles.few)}>
    <Panel title="1분마다의 시세" sub="장 시작 전과 마감 뒤도 함께" flush className={styles.minutes}>
      <MinuteList symbol={stock.symbol} label="1분마다의 시세" at={over ? kstEpoch(f.day, '20:00') : undefined} />
    </Panel>
    <Daily rows={liveDaily(f.daily, stock)} day={f.day} pick={pick} />
    <Panel title="체결로 계산하는 값" className={styles.absent}>
      <Missing what="체결" text="체결강도, 산 체결과 판 체결, 가격대별 거래량, 큰 체결은 체결 하나하나가 있어야 계산할 수 있어요." />
    </Panel>
  </div>
);

function Day({ flow: f, stock, pick }: DayProps) {
  return (
    <div className={styles.grid}>
      <Panel title="체결강도" sub="정규장" className={styles.strength}><Strength flow={f} stock={stock} /></Panel>
      <Panel title="산 체결과 판 체결" sub="정규장" className={styles.sides}>
        <Split
          label="산 체결과 판 체결의 수량"
          parts={[
            { name: '산 체결', value: f.sides.buy, text: `${num(f.sides.buy)}주`, color: 'var(--up)' },
            { name: '판 체결', value: f.sides.sell, text: `${num(f.sides.sell)}주`, color: 'var(--down)' },
          ]}
        />
      </Panel>
      <Panel title="가격대별 거래량" sub="정규장" className={styles.prices}><PriceBands flow={f} stock={stock} /></Panel>
      <Big rows={f.big} />
      <Daily rows={liveDaily(f.daily, stock)} day={f.day} pick={pick} />
    </div>
  );
}

const WORD = { buy: '매수', sell: '매도', unknown: '' } as const;
const COLOUR = { buy: 'up', sell: 'down', unknown: 'flat' } as const;

/** 금액이 큰 체결부터 */
const Big = ({ rows }: { rows: Flow['big'] }) => (
  <Panel title="큰 체결" sub="금액이 큰 순서" flush className={styles.bigs}>
    <Table label="큰 체결" dense>
      <thead>
        <tr><Th>시각</Th><Th num>가격</Th><Th num>수량</Th><Th num>금액</Th></tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            <Td className={styles.time}>{hms(r.t)}</Td>
            <Td num className={dirClass(r.change_pct)}>{num(r.price)}</Td>
            <Td num className={cx(styles.quantity, COLOUR[r.side])}><small>{WORD[r.side]}</small>{num(r.volume)}</Td>
            <Td num>{`${short(r.price * r.volume)}원`}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  </Panel>
);

/** 저장된 모든 날. 날짜를 누르면 위의 표들이 그날로 바뀐다 */
const Daily = ({ rows, day, pick }: { rows: readonly DailyRow[]; day: string; pick: (day: string) => void }) => (
  <Panel title="일별 시세" sub="정규장" flush className={styles.daily}>
    <Table label="일별 시세" dense>
      <thead>
        <tr>
          <Th>날짜</Th><Th num>종가</Th><Th num>등락률</Th><Th num>시가</Th><Th num>고가</Th><Th num>저가</Th>
          <Th num>거래량</Th><Th num>거래대금</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map((d) => (
          <tr key={d.day} data-here={d.day === day || undefined}>
            <Td>
              <button type="button" className={styles.pick} aria-pressed={d.day === day} onClick={() => pick(d.day)}>
                {longDay(d.day)}
              </button>
            </Td>
            <Td num>{num(d.close)}</Td>
            <Td num><Change pct={d.change_pct} /></Td>
            <Td num>{num(d.open)}</Td>
            <Td num>{num(d.high)}</Td>
            <Td num>{num(d.low)}</Td>
            <Td num>{num(d.volume)}</Td>
            <Td num>{`${short(d.value)}원`}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  </Panel>
);

const Bones = () => (
  <div className={styles.grid}>
    <Panel title="체결강도" className={styles.strength}><Skeleton height={248} /></Panel>
    <Panel title="산 체결과 판 체결" className={styles.sides}><Skeleton height={72} /></Panel>
    <Panel title="가격대별 거래량" className={styles.prices}><Skeleton height={520} /></Panel>
    <Panel title="큰 체결" className={styles.bigs}><Skeleton height={520} /></Panel>
  </div>
);
