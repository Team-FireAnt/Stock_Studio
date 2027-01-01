import { useNavigate } from "react-router";
import { Link, NavLink } from "@/components/link";
import { Icon, Logo } from "@/components/Icon";
import { classes, InfoTip, PopoverButton } from "@/components/ui";
import { reasonOf } from "@/lib/api";
import { marketState } from "@/lib/clock";
import { theme, useTheme, useWindowWidth } from "@/lib/settings";
import { useStore } from "@/lib/store";
import { showToast } from "@/lib/toast";
import { logOut, useLoginPath, useUser } from "@/lib/user";
import { AccountBadge } from "@/strategy/account";
import { AlertBell } from "./Alerts";
import { StrategyMenu } from "./StrategyMenu";
import { pickStock } from "./StockSearch";

const MENU = [
  { to: "/", label: "홈" },
  { to: "/strategies", label: "전략" },
  { to: "/backtests", label: "백테스트" },
  { to: "/charts", label: "멀티차트" },
  { to: "/my", label: "내 투자" },
];

export function useOpenSearch(): () => Promise<void> {
  const navigate = useNavigate();
  return async () => {
    const stock = await pickStock({ title: "종목 검색", action: "열기" });
    if (stock) void navigate(`/stock/${stock.code}`);
  };
}

export function TopBar() {
  const width = useWindowWidth();
  const user = useUser();
  const mode = useTheme();
  const login = useLoginPath();
  const openSearch = useOpenSearch();
  const state = useStore(marketState);
  const small = width < 1120;
  const tiny = width < 960;
  return (
    <header className="topbar">
      <Link to="/" className="brand" aria-label="Stock Studio 홈"><Logo />{!small && <strong>Stock Studio</strong>}</Link>
      {state?.source === "sample" && (
        <InfoTip label="시험 시세" icon={<span className="source-badge">시험 시세</span>}>
          지어낸 회사로 도는 시험 서버예요. 가격, 공시, 회사 사이의 관계도 모두 실제가 아니에요.
        </InfoTip>
      )}
      <nav aria-label="메뉴">
        {MENU.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.to === "/"} className={({ isActive }) => classes("nav-item", isActive && "active")}>{item.label}</NavLink>
        ))}
      </nav>
      <span className="grow" />
      <StrategyMenu compact={width < 760} />
      {tiny
        ? <button type="button" className="icon-button large" aria-label="종목 검색" title="종목 검색 ( / )" onClick={() => void openSearch()}><Icon name="search" /></button>
        : (
          <button type="button" className={classes("search-button", small && "short")} onClick={() => void openSearch()}>
            <Icon name="search" size={18} /><span className="grow">종목 검색</span><kbd>/</kbd>
          </button>
        )}
      <AlertBell />
      <button type="button" className="icon-button large" aria-label={mode === "dark" ? "밝은 화면으로" : "어두운 화면으로"} title={mode === "dark" ? "밝은 화면으로" : "어두운 화면으로"} onClick={() => theme.set(mode === "dark" ? "light" : "dark")}>
        <Icon name={mode === "dark" ? "sun" : "moon"} />
      </button>
      {user === null && <Link className="button small" to={login}>로그인</Link>}
      {user && (
        <PopoverButton label="내 계정" align="right" width={250} buttonClass="user-button" className="menu" button={<><AccountBadge /><span className="user-face">{user.nickname.slice(0, 1)}</span></>}>
          {(close) => (
            <>
              <div className="user-card">
                <strong>{user.nickname}</strong>
                <span className="muted ellipsis">{user.email}</span>
                <AccountBadge long />
              </div>
              <Link className="menu-item" to="/my" onClick={close}><Icon name="wallet" size={18} /> 내 투자</Link>
              <Link className="menu-item" to="/my/connection" onClick={close}><Icon name="link" size={18} /> 증권사 계좌 연결</Link>
              <button
                type="button" className="menu-item"
                onClick={() => {
                  close();
                  logOut().then(() => showToast("로그아웃했어요."), (error: unknown) => showToast(reasonOf(error), "bad"));
                }}
              >
                <Icon name="logout" size={18} /> 로그아웃
              </button>
            </>
          )}
        </PopoverButton>
      )}
    </header>
  );
}
