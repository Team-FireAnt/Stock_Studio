import { Component, useEffect, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";
import { Link } from "@/components/link";
import { Icon } from "@/components/Icon";
import { classes, ConfirmHost } from "@/components/ui";
import { marketState, serverNow, timeLabel } from "@/lib/clock";
import { number, percent, toneOf } from "@/lib/format";
import { marketSocket } from "@/lib/market-socket";
import { useEverySecond } from "@/lib/settings";
import { useStore } from "@/lib/store";
import { dismissToast, toasts } from "@/lib/toast";
import { useUser } from "@/lib/user";
import { reconnectUserSocket, userLink } from "@/lib/user-socket";
import { SidePanel } from "./SidePanel";
import { isPicking, StockSearchHost } from "./StockSearch";
import { TopBar, useOpenSearch } from "./TopBar";

export function Shell({ children }: { children: ReactNode }) {
  const openSearch = useOpenSearch();
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey || isPicking()) return;
      const target = event.target as HTMLElement;
      if (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) || document.querySelector('[aria-modal="true"]')) return;
      event.preventDefault();
      void openSearch();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [openSearch]);
  return (
    <div className="app">
      <a className="skip" href="#main">본문으로</a>
      <TopBar />
      <ConnectionBand />
      <div className="app-body">
        <main id="main" tabIndex={-1}>{children}</main>
        <SidePanel />
      </div>
      <BottomBar />
      <Toasts />
      <StockSearchHost />
      <ConfirmHost />
    </div>
  );
}

const SHORT_BREAK = 2500;
/** 곧 이어지는 짧은 끊김은 알리지 않는다. */
function useLost(isLost: boolean): boolean {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (!isLost) {
      setShown(false);
      return;
    }
    const timer = setTimeout(() => setShown(true), SHORT_BREAK);
    return () => clearTimeout(timer);
  }, [isLost]);
  return shown;
}

/** 실시간 연결이 끊기면 띠로 알린다(FE-SHELL-10). 시세와 내 계좌는 다른 서버가 보내서 하나만 끊길 수 있다. */
function ConnectionBand() {
  const link = useStore(marketSocket.link);
  const user = useUser();
  const noMarket = useLost(link !== "open");
  const noUser = useLost(useStore(userLink) !== "open");
  if (!noMarket && !noUser) return null;
  const what = !noMarket ? (user ? "내 주문과 계좌를 실시간으로 받는 연결이 끊겼어요." : "새 의견을 실시간으로 받는 연결이 끊겼어요.") : "실시간 연결이 끊겼어요.";
  return (
    <div className="connection-band" role="status">
      <Icon name="warn" size={16} /> {noMarket && link === "refused" ? marketSocket.refusal : `${what} 다시 잇고 있어요.`} 지금 보이는 값은 마지막으로 받은 값이에요.
      <button type="button" className="text-button" onClick={() => { marketSocket.reconnectNow(); reconnectUserSocket(); }}>지금 다시 잇기</button>
    </div>
  );
}

const SESSIONS = { pre: "장 시작 전 거래", regular: "정규장", after: "장 마감 뒤 거래", closed: "장 닫힘" } as const;

function BottomBar() {
  const indices = useStore(marketSocket.indices);
  const state = useStore(marketState);
  const link = useStore(marketSocket.link);
  const lamp = link !== "open" ? "warn" : state && state.session !== "closed" ? "on" : "";
  const navigate = useNavigate();
  return (
    <footer className="bottombar">
      <span className={classes("lamp", lamp)} title={link === "open" ? "실시간으로 받고 있어요" : "연결이 끊겼어요"} />
      {[["KOSPI", "코스피"], ["KOSDAQ", "코스닥"]].map(([name, label]) => {
        const index = indices.find((item) => item.name === name);
        return (
          <button key={name} type="button" className="bottom-index" onClick={() => void navigate(`/index/${name.toLowerCase()}`)}>
            {label} <b>{number(index?.value, 2)}</b> <span className={toneOf(index?.change_pct)}>{percent(index?.change_pct)}</span>
          </button>
        );
      })}
      <span className="grow" />
      <Link to="/data" className="muted">데이터 상태</Link>
      {state && <span>{state.holiday ? `쉬는 날(${state.holiday})` : SESSIONS[state.session]}</span>}
      <Clock />
    </footer>
  );
}

function Clock() {
  useEverySecond();
  return <time>{timeLabel(serverNow(), true)} KST</time>;
}

function Toasts() {
  const list = useStore(toasts);
  return (
    <div className="toasts" role="status" aria-live="polite">
      {list.map((toast) => (
        <div key={toast.id} className={classes("toast", toast.tone)}>
          <span className="grow">{toast.text}</span>
          {toast.link && <Link to={toast.link.to} className="text-button" onClick={() => dismissToast(toast.id)}>{toast.link.label}</Link>}
          <button type="button" aria-label="닫기" onClick={() => dismissToast(toast.id)}><Icon name="close" size={16} /></button>
        </div>
      ))}
    </div>
  );
}

/** 한 화면의 오류가 다른 화면을 막지 않는다(FE-UI-05). 주소가 바뀌면 다시 그려 본다. */
export function PageBoundary({ children }: { children: ReactNode }) {
  const location = useLocation();
  return <Boundary key={location.pathname.split("/")[1]}>{children}</Boundary>;
}

class Boundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const stale = /dynamically imported module|Importing a module script failed|Failed to fetch/i.test(error.message);
    return (
      <div className="empty page-problem">
        <strong>{stale ? "화면 파일을 받지 못했어요" : "이 화면에서 문제가 생겼어요"}</strong>
        <span>{stale ? "연결이 끊겼거나 새 판이 올라왔어요." : "다른 화면은 그대로 쓸 수 있어요."}</span>
        <button type="button" className="button" onClick={() => (stale ? location.reload() : this.setState({ error: null }))}>다시 열기</button>
      </div>
    );
  }
}
