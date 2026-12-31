import { useMemo } from 'react';
import { isUnlinked, useApi } from '../api/client';
import type { Theme } from '../api/types';
import { longDay } from '../format';
import { useIndices } from '../state/indices';
import { useStatus, useUnopened } from '../state/status';
import { Page } from '../ui';
import { dayNote } from './home/dayNote';
import { Guide } from './home/Guide';
import styles from './home/Home.module.css';
import { Markets } from './home/Markets';
import { RankPanel } from './home/RankPanel';
import { Themes } from './home/Themes';
import { useView } from './home/useView';

/** 테마의 등락률을 다시 읽는 간격(ms) */
const EVERY = 10_000;
const NONE: Theme[] = [];

/** 시세가 있는 종목이 하나도 없는 테마는 뺀다 */
const withPrices = (themes: Theme[]) => themes.filter((t) => t.total > 0);

/** 지금 시장에서 무엇이 움직이고, 그때 무슨 일이 함께 있었는지. 표의 모습은 모두 주소에 남는다 */
export default function Home() {
  const [view, change] = useView();
  const status = useStatus();
  const unopened = useUnopened(); // 정규장이 처음 열리기 전에는 테마의 등락률이 없다. 아래의 표가 까닭을 말한다
  const read = useApi<Theme[]>(unopened ? null : '/themes', { every: EVERY });
  const themes = useMemo(() => read.data && withPrices(read.data), [read.data]);
  const indices = useIndices();
  // 지수를 받을 곳이 없거나 하나도 오지 않았으면 자리를 두지 않는다
  const known = indices.data ? indices.data.items.length > 0 : !isUnlinked(indices.error);
  return (
    <Page title={status ? `${longDay(status.day)} 시장` : '시장'} sub={<Note />} className={styles.page}>
      <Guide />
      {!unopened && (
        <div className={styles.now} data-alone={!known || undefined}>
          {known && <Markets />}
          <Themes
            themes={{ ...read, data: themes }} chosen={view.filters.theme}
            onChoose={(theme) => change({ filters: { ...view.filters, theme }, open: null })}
          />
        </div>
      )}
      <RankPanel view={view} change={change} themes={themes ?? NONE} />
    </Page>
  );
}

/** 왜 그날의 시장을 보여 주는지 */
function Note() {
  const status = useStatus();
  const { data } = useIndices();
  return status && data && dayNote(status, data.at);
}
