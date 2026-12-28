import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router';
import { query, UNLINKED, useApi } from '../api/client';
import type { Pipeline } from '../api/types';
import { Unopened } from '../parts/Missing';
import { useStatus, useUnopened } from '../state/status';
import { Empty, ErrorBox, Page, Panel, Skeleton } from '../ui';
import { DayPicker } from './data/DayPicker';
import { DaySummary } from './data/DaySummary';
import { Files } from './data/Files';
import { MinutePanel } from './data/MinutePanel';
import { StockPanel } from './data/StockPanel';
import { TablePanel } from './data/TablePanel';
import styles from './data/Data.module.css';

/** 오늘의 기록을 다시 읽는 간격(ms). 체결을 모으는 서버가 결과를 기억하는 시간과 같다 */
const EVERY = 20_000;

/** 데이터 상태. 수집기가 저장한 시세가 제때, 빠짐없이 들어오는지 본다. 1분봉 파일을 읽을 때는 무엇이 담겨 있는지 본다 */
export default function Data() {
  const status = useStatus();
  const [params, setParams] = useSearchParams();
  const today = status?.day;
  const day = params.get('day') ?? today;
  const unopened = useUnopened();
  // 정규장이 열리기 전에도 파일에는 그 앞의 봉이 있다. 날을 적어서 물으면 서버는 그날의 시세가 없다고 답한다
  const { data, error, reload } = useApi<Pipeline>(day ? `/pipeline${query({ day: unopened ? null : day })}` : null, {
    every: day === today ? EVERY : undefined,
  });
  // 다른 날을 읽는 동안 앞의 날을 흐리게 남겨 둔다
  const [last, setLast] = useState<Pipeline>();
  useEffect(() => {
    if (data) setLast(data);
  }, [data]);
  const shown = data ?? (error ? undefined : last);
  const change = (next: string) => setParams(next === today ? {} : { day: next }, { replace: true });

  return (
    <Page title="데이터 상태">
      {/* 시세가 들어오고 있는지 알려 주는 곳이 아직 없다 */}
      <Panel><Empty title={UNLINKED} /></Panel>
      {day && !unopened && <DayPicker day={day} days={shown?.days ?? status?.days ?? [day]} onChange={change} />}
      {unopened && shown && !shown.bars.length ? <Panel><Unopened /></Panel> : shown ? (
        <div className={styles.record} data-old={!data || undefined}>
          {shown.total ? (
            <>
              <DaySummary data={shown} total={shown.total} />
              <div className={styles.columns}>
                <MinutePanel data={shown} />
                <div className={styles.side}>
                  <StockPanel worst={shown.worst} total={shown.total} />
                  <TablePanel tables={shown.tables} />
                </div>
              </div>
            </>
          ) : <Files data={shown} />}
        </div>
      ) : error ? (
        <Panel>
          <ErrorBox error={error} onRetry={reload} />
        </Panel>
      ) : (
        <Bones />
      )}
    </Page>
  );
}

const Bones = () => (
  <div className={styles.record}>
    <Panel><Skeleton height={92} /></Panel>
    <div className={styles.columns}>
      <Panel title="1분마다"><Skeleton height={490} /></Panel>
      <div className={styles.side}>
        <Panel title="종목별 확인"><Skeleton height={280} /></Panel>
        <Panel title="저장된 양"><Skeleton height={180} /></Panel>
      </div>
    </div>
  </div>
);
