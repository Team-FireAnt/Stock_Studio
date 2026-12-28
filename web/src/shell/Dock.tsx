import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router';
import { openDock, uncover, useDock, type DockTab } from '../state/dock';
import { Icon, type IconName } from '../ui';
import { HoldPanel } from './HoldPanel';
import { RecentPanel } from './RecentPanel';
import { WatchPanel } from './WatchPanel';
import styles from './Dock.module.css';

const TABS: { tab: DockTab; icon: IconName; label: string }[] = [
  { tab: 'watch', icon: 'star', label: '관심' },
  { tab: 'hold', icon: 'wallet', label: '보유' },
  { tab: 'recent', icon: 'clock', label: '최근 본' },
];
const PANELS = { watch: WatchPanel, hold: HoldPanel, recent: RecentPanel };

/** 오른쪽 끝의 단추 세 개와, 누르면 열리는 내 종목 패널. 좁은 화면에서는 본문 위에 겹쳐 열린다 */
export function Dock() {
  const open = useDock();
  const rail = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  const Panel = open && PANELS[open];

  // 종목을 골라 화면이 바뀌면, 본문을 가리고 있던 패널은 비킨다
  useEffect(uncover, [pathname]);

  function close() {
    rail.current?.querySelector<HTMLElement>('[aria-expanded=true]')?.focus(); // 패널과 함께 초점이 사라지지 않게
    openDock(null);
  }

  return (
    <aside aria-label="내 종목" className={styles.dock}>
      <div ref={rail} className={styles.rail}>
        {TABS.map(({ tab, icon, label }) => (
          <button
            key={tab} type="button" aria-expanded={tab === open} aria-controls={tab === open ? 'dock-panel' : undefined}
            onClick={() => openDock(tab === open ? null : tab)}
          >
            <Icon name={icon} />
            {label}
          </button>
        ))}
      </div>
      {Panel && (
        <div id="dock-panel" className={styles.panel} onKeyDown={(e) => e.key === 'Escape' && close()}>
          <Panel close={close} />
        </div>
      )}
    </aside>
  );
}
