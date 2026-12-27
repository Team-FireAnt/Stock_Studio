import { Link, NavLink } from 'react-router';
import { openSearch } from '../state/search';
import { useTheme } from '../state/theme';
import { Icon, IconButton } from '../ui';
import { Alerts } from './Alerts';
import { DataBadge } from './DataBadge';
import { Logo } from './Logo';
import { MyStrategies } from './MyStrategies';
import styles from './TopBar.module.css';

const PAGES = [
  { to: '/', label: '홈' },
  { to: '/strategies', label: '전략' },
  { to: '/backtests', label: '백테스트' },
  { to: '/charts', label: '멀티차트' },
  { to: '/my', label: '내 투자' },
];

export function TopBar() {
  const [theme, setTheme] = useTheme();
  const dark = theme === 'dark';
  return (
    <header className={styles.bar}>
      <Link to="/" aria-label="Stock Studio 홈" className={styles.brand}>
        <Logo />
        <span>Stock Studio</span>
      </Link>
      <DataBadge />
      <nav aria-label="주 메뉴" className={styles.nav}>
        {PAGES.map((p) => (
          <NavLink key={p.to} to={p.to} end={p.to === '/'}>
            {p.label}
          </NavLink>
        ))}
      </nav>
      <MyStrategies />
      <button
        type="button" className={styles.search} aria-label="종목 검색" aria-haspopup="dialog" aria-keyshortcuts="/"
        onClick={openSearch}
      >
        <Icon name="search" size={18} />
        <span>종목 검색</span>
        <kbd>/</kbd>
      </button>
      <Alerts />
      <IconButton
        icon={dark ? 'sun' : 'moon'} label={dark ? '밝은 테마로' : '어두운 테마로'}
        onClick={() => setTheme(dark ? 'light' : 'dark')}
      />
    </header>
  );
}
