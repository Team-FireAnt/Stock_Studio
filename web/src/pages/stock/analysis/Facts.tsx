import type { StockDetail } from '../../../api/types';
import { num } from '../../../format';
import { Unopened } from '../../../parts/Missing';
import { useDayName } from '../../../state/day';
import { useIndices } from '../../../state/indices';
import { useHas, useUnopened } from '../../../state/status';
import { Change, Icon, Panel, Skeleton } from '../../../ui';
import { canOpen } from '../news';
import styles from './Facts.module.css';

/** 화면에 보이는 날 이 종목에 있던 일. 시장과 테마를 나란히 두어 혼자 움직였는지 견줄 수 있게 한다 */
export function Facts({ stock }: { stock: StockDetail | undefined }) {
  const { on } = useDayName();
  const known = useHas('filings');
  const unopened = useUnopened();
  const indices = useIndices().data;
  const market = indices?.items.find((i) => i.market === stock?.market);
  if (!stock) return <Panel title={`${on} 있던 일`}><Skeleton height={150} /></Panel>;
  if (unopened) return <Panel title={`${on} 있던 일`}><Unopened /></Panel>;
  const { volume, volume_ratio, reasons, themes } = stock;
  return (
    <Panel title={`${on} 있던 일`}>
      <dl className={styles.facts}>
        <div><dt>{stock.name}</dt><dd><Change pct={stock.change_pct} /></dd></div>
        {market && <div><dt>{market.name}{indices?.note && <> <small>수집 종목 기준</small></>}</dt><dd><Change pct={market.change_pct} /></dd></div>}
        {themes.map((t) => (
          <div key={t.name}>
            <dt>{t.name} 테마 {t.total > 0 && <small>{t.total}종목 중 {t.up}종목 오름</small>}</dt>
            <dd><Change pct={t.change_pct} /></dd>
          </div>
        ))}
        <div>
          <dt>거래량 <small>{num(volume)}주</small></dt>
          <dd>{volume_ratio === null ? '견줄 날이 없어요' : `평소의 ${volume_ratio.toFixed(1)}배`}</dd>
        </div>
      </dl>
      {reasons.length > 0 ? (
        <ul className={styles.reasons}>
          {reasons.map((r, i) => (
            <li key={i}>
              <span>{r.label}</span>
              {canOpen(r.link) ? (
                <a href={r.link} target="_blank" rel="noreferrer">
                  {r.text} <Icon name="external" size={13} label="새 창에서 열기" />
                </a>
              ) : r.text}
            </li>
          ))}
        </ul>
      ) : (
        <p className={styles.none}>
          {known ? `${on} 들어온 공시나 함께 움직인 테마가 없어요.` : '공시와 뉴스는 시세 서버가 아직 주지 않아요.'}
        </p>
      )}
    </Panel>
  );
}
