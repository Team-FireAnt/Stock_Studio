import { Activity, type ReactNode } from 'react';
import type { Strategy } from '../../api/types';
import { cx } from '../../ui';
import type { StrategyFile } from './file';
import { Header, nameOf, Trouble } from './Header';
import type { Mode, Tab } from './layout';
import { Live } from './Live';
import styles from './Strategies.module.css';
import { Workspace } from './Workspace';

export interface OpenedProps {
  id: number;
  /** 지운 전략이면 없다. 그래도 켰던 기록은 볼 수 있다 */
  file: StrategyFile | undefined;
  /** 목록에서 지워졌으면 없다 */
  row: Strategy | undefined;
  /** 실행 상황을 보는지. 아니면 만들기다 */
  live: boolean;
  /** 실행 상황에서 볼 실행 */
  run: number | undefined;
  /** 전략 화면 전체의 너비(px) */
  width: number;
  mode: Mode;
  tab: Tab;
  onTab: (tab: Tab) => void;
  list: ReactNode;
  onRename: () => void;
  /** 지금 화면의 코드로 새 전략을 만든다 */
  onKeepAsNew: (name: string) => void;
}

/** 열어 둔 전략. 머리는 그대로 두고 그 아래에서 만들기와 실행 상황을 바꿔 본다 */
export function Opened({ id, file, row, live, run, width, mode, tab, onTab, list, onRename, onKeepAsNew }: OpenedProps) {
  const narrow = mode === 'narrow';
  return (
    <div className={styles.opened} hidden={narrow && tab === 'list'}>
      <section aria-label="열어 둔 전략" className={cx(styles.panel, styles.top)} hidden={narrow && tab === 'chat'}>
        {file ? (
          <>
            <Header {...{ file, row, live, list, onRename }} areas={!narrow && !live} />
            <Trouble file={file} onKeepAsNew={() => onKeepAsNew(nameOf(file, row))} />
          </>
        ) : (
          <header className={styles.gone}>
            {list}
            <h2>목록에 없는 전략</h2>
          </header>
        )}
      </section>
      <div className={styles.views}>
        {file && (
          // 실행 상황을 보고 와도 적던 말과 보던 차트가 그대로 있다. 가려져 있는 동안에는 아무것도 읽지 않는다
          <Activity mode={live ? 'hidden' : 'visible'}>
            <Workspace {...{ file, row, width, mode, tab, onTab }} />
          </Activity>
        )}
        {live && <Live {...{ id, row, run }} />}
      </div>
    </div>
  );
}
