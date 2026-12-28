import type { Pipeline } from '../../api/types';
import { hm, num, share } from '../../format';
import { useNow } from '../../state/status';
import { cx, Panel, Stat } from '../../ui';
import styles from './DaySummary.module.css';
import { busiest, gapsIn, minutesIn, usualDelay, usualSlow } from './quality';

/** 그날 받은 체결이 빠짐없이, 제때 왔는지를 줄인 숫자 */
export function DaySummary({ data: { day, minutes }, total }: { data: Pipeline; total: NonNullable<Pipeline['total']> }) {
  const gaps = gapsIn(minutes, day, useNow());
  const top = busiest(minutes);
  const slow = usualSlow(minutes);
  return (
    <Panel>
      <div className={styles.stats}>
        <Stat label="받은 체결" sub={`${num(total.symbols)}종목`}>{num(total.trades)}건</Stat>
        <Stat
          label="두 번 온 체결" sub="가격과 거래량에는 한 번만" help="연결이 끊겼다 이어지면 같은 체결을 다시 받기도 해요. 조금 있는 것은 정상이에요."
        >
          {num(total.duplicates)}건
        </Stat>
        <Stat label="빠진 양" sub={total.missing ? `전체의 ${share(total.missing_pct, 4)}` : '빠진 것이 없어요'}>
          <span className={cx(total.missing > 0 && styles.bad)}>{num(total.missing)}주</span>
        </Stat>
        <Stat
          label="정규장의 빈 시간" sub={gaps.length ? gaps.slice(0, 2).map((g) => `${hm(g.from)}~${hm(g.to)}`).join(', ') : '끊긴 적이 없어요'}
          help="09:00부터 15:20 사이에 어떤 종목도 체결이 들어오지 않은 시간이에요. 수집기가 꺼져 있던 시간은 빠진 양에 나타나지 않을 수 있어서 따로 봐요."
        >
          <span className={cx(gaps.length > 0 && styles.bad)}>{num(minutesIn(gaps))}분</span>
        </Stat>
        <Stat
          label="도착까지 보통" sub={slow !== null && `느린 1%는 ${slow.toFixed(1)}초`}
          help="거래소가 적은 체결 시각부터 수집기가 받을 때까지예요. 거래소 시각이 초 단위로 잘려 있어서 실제보다 최대 1초 길게 나와요."
        >
          {usualDelay(minutes)?.toFixed(1) ?? '–'}초
        </Stat>
        <Stat label="가장 바쁜 1초" sub={top && `${hm(top.t)}쯤`}>{top ? `${num(top.peak_per_s)}건` : '–'}</Stat>
      </div>
      <p className={styles.note}>빠진 양은 거래소가 체결마다 보내는 누적 거래량에서 받은 체결의 수량을 뺀 값이에요. 빠진 체결은 채워 넣지 않고 빠진 채로 보여 줘요.</p>
    </Panel>
  );
}
