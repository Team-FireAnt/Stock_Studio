import { useEffect, useRef } from 'react';
import { Outlet, ScrollRestoration, useLocation, useMatch } from 'react-router';
import { addRecentStock } from '../state/recent';
import { Toaster } from '../ui/Toaster';
import { TooltipHost } from '../ui/Tooltip';
import { Dock } from './Dock';
import { Notice } from './Notice';
import { OffDialog } from './OffDialog';
import { Search } from './Search';
import { ServerGate } from './ServerGate';
import { StatusBar } from './StatusBar';
import { TopBar } from './TopBar';
import styles from './Shell.module.css';

/** 모든 화면을 감싸는 틀. 위에 메뉴, 오른쪽에 내 종목, 아래에 시장과 연결 상태가 있다 */
export function Shell() {
  const main = useRef<HTMLElement>(null);
  const path = useLocation().pathname;
  const page = path.split('/')[1];
  const shown = useRef(page);
  const symbol = useMatch('/stock/:symbol/*')?.params.symbol;

  // 다른 화면으로 옮기면 초점도 새 본문의 처음으로 옮긴다. 같은 화면 안에서 탭이나 목록을 고를 때는 그대로 두지만,
  // 누른 것이 사라졌으면 역시 본문으로 옮긴다. 그대로 두면 다음 Tab 이 화면 밖의 메뉴에서 다시 시작한다
  useEffect(() => {
    const moved = shown.current !== page;
    shown.current = page;
    if (moved || document.activeElement === document.body) main.current?.focus({ preventScroll: true });
  }, [page, path]);

  useEffect(() => {
    if (symbol) addRecentStock(symbol);
  }, [symbol]);

  return (
    <ServerGate>
      <div className={styles.shell}>
        <button type="button" className={styles.skip} onClick={() => main.current?.focus()}>
          본문으로 건너뛰기
        </button>
        <div className={styles.top}>
          <TopBar />
          <Notice />
        </div>
        <main ref={main} tabIndex={-1} className={styles.main}>
          <Outlet />
        </main>
        <Dock />
        <StatusBar />
        <OffDialog />
        <Search />
        <Toaster />
        <TooltipHost />
      </div>
      <ScrollRestoration />
    </ServerGate>
  );
}
