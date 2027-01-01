import { useState, type ReactNode } from "react";
import { Link, NavLink } from "@/components/link";
import { Icon, type IconName } from "@/components/Icon";
import { StockName } from "@/components/stock";
import { classes, Problem, Skeleton } from "@/components/ui";
import { number, percent, shares, signedWon, toneOf } from "@/lib/format";
import { recentStocks, sidePanel, useVisible, useWindowWidth, type SidePanel as PanelName } from "@/lib/settings";
import { useLiveStock } from "@/lib/stocks";
import { useStore } from "@/lib/store";
import type { Holding } from "@/lib/types";
import { useLoginPath, useUser } from "@/lib/user";
import { saveWatchlist, useWatchlist } from "@/lib/watchlist";
import { AccountBadge, useLiveAccount } from "@/strategy/account";
import { pickStock } from "./StockSearch";

const PANELS: { id: PanelName; label: string; icon: IconName }[] = [
  { id: "watch", label: "관심", icon: "star" },
  { id: "holdings", label: "보유", icon: "wallet" },
  { id: "recent", label: "최근 본", icon: "clock" },
];
const TITLES: Record<PanelName, string> = { watch: "관심 종목", holdings: "보유 종목", recent: "최근 본 종목" };
const NARROW = 1100; // 이보다 좁으면 칸을 화면 위에 띄운다

export function SidePanel() {
  const saved = useStore(sidePanel);
  const [floating, setFloating] = useState<PanelName | null>(null);
  const narrow = useWindowWidth() < NARROW;
  const open = narrow ? floating : saved;
  const toggle = (id: PanelName) => {
    if (narrow) setFloating((now) => (now === id ? null : id));
    else sidePanel.set((now) => (now === id ? null : id));
  };
  return (
    <>
      {narrow && open && <div className="side-cover" onPointerDown={() => setFloating(null)} />}
      {open && (
        <aside className={classes("side-panel", narrow && "floating")} aria-label={TITLES[open]} onClick={(event) => narrow && (event.target as Element).closest("a") && setFloating(null)}>
          {open === "watch" && <WatchPanel />}
          {open === "holdings" && <HoldingsPanel />}
          {open === "recent" && <RecentPanel />}
        </aside>
      )}
      <div className="side-rail" role="group" aria-label="옆 칸">
        {PANELS.map((panel) => (
          <button key={panel.id} type="button" aria-pressed={open === panel.id} onClick={() => toggle(panel.id)}>
            <Icon name={panel.icon} /><span>{panel.label}</span>
          </button>
        ))}
      </div>
    </>
  );
}

function Head({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="side-head"><h2>{title}</h2><span className="grow" />{children}</div>;
}

function NeedLogin({ what }: { what: string }) {
  const login = useLoginPath();
  return (
    <div className="empty">
      <strong>로그인하면 {what} 볼 수 있어요</strong>
      <Link to={login} className="button small">로그인</Link>
    </div>
  );
}

function StockRow({ code, onRemove, onDrag }: { code: string; onRemove?: () => void; onDrag?: { start: () => void; over: () => void; end: () => void } }) {
  const [ref, visible] = useVisible<HTMLLIElement>();
  const stock = useLiveStock(code, visible);
  if (stock === null) return null;
  return (
    <li ref={ref} draggable={onDrag !== undefined} onDragStart={onDrag?.start} onDragOver={(event) => { event.preventDefault(); onDrag?.over(); }} onDragEnd={onDrag?.end}>
      <NavLink to={`/stock/${code}`} className={({ isActive }) => classes("side-row", isActive && "active")} draggable={false}>
        <StockName code={code} name={stock?.name} market={stock?.market} />
        <span className="grow" />
        <span className="price-change"><strong>{number(stock?.price)}</strong><small className={toneOf(stock?.change_pct)}>{percent(stock?.change_pct)}</small></span>
      </NavLink>
      {onRemove && <button type="button" className="side-remove" aria-label={`${stock?.name ?? code} 빼기`} onClick={onRemove}><Icon name="close" size={14} /></button>}
    </li>
  );
}

function WatchPanel() {
  const user = useUser();
  const { codes, query } = useWatchlist();
  const [order, setOrder] = useState<string[] | null>(null);
  const [dragging, setDragging] = useState<string | null>(null);
  const shown = order ?? codes;
  const add = async () => {
    const stock = await pickStock({ title: "관심 종목에 넣기", action: "넣기", exclude: codes });
    if (stock) void saveWatchlist([stock.code, ...codes]);
  };
  return (
    <>
      <Head title="관심 종목">{user && <button type="button" className="icon-button" aria-label="관심 종목에 넣기" onClick={() => void add()}><Icon name="plus" /></button>}</Head>
      {!user && <NeedLogin what="관심 종목을" />}
      {user && !query.data && (query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <div className="side-pad"><Skeleton rows={4} height={36} /></div>)}
      {user && query.data && codes.length === 0 && <div className="empty"><strong>관심 종목이 없어요</strong><span>종목 옆의 별을 누르면 여기에 모여요.</span></div>}
      <ul className="side-list">
        {shown.map((code) => (
          <StockRow
            key={code} code={code} onRemove={() => void saveWatchlist(codes.filter((item) => item !== code))}
            onDrag={{
              start: () => setDragging(code),
              over: () => {
                if (!dragging || dragging === code) return;
                const next = shown.filter((item) => item !== dragging);
                next.splice(shown.indexOf(code), 0, dragging);
                setOrder(next);
              },
              end: () => {
                if (order && order.join() !== codes.join()) void saveWatchlist(order);
                setOrder(null);
                setDragging(null);
              },
            }}
          />
        ))}
      </ul>
    </>
  );
}

function HoldingRow({ holding }: { holding: Holding }) {
  const [ref, visible] = useVisible<HTMLLIElement>();
  const stock = useLiveStock(holding.code, visible);
  return (
    <li ref={ref}>
      <NavLink to={`/stock/${holding.code}`} className={({ isActive }) => classes("side-row", isActive && "active")}>
        <StockName code={holding.code} name={holding.name} sub={<>{shares(holding.shares)} <span className={toneOf(holding.pnl)}>{signedWon(holding.pnl)}</span></>} />
        <span className="grow" />
        <span className="price-change"><strong>{number(stock?.price ?? holding.price)}</strong><small className={toneOf(stock?.change_pct)}>{percent(stock?.change_pct)}</small></span>
      </NavLink>
    </li>
  );
}

function HoldingsPanel() {
  const user = useUser();
  const { data, error, reload } = useLiveAccount();
  return (
    <>
      <Head title="보유 종목">{user && <AccountBadge />}</Head>
      {!user && <NeedLogin what="보유 종목을" />}
      {user && !data && (error ? <Problem error={error} onRetry={() => void reload()} /> : <div className="side-pad"><Skeleton rows={4} height={36} /></div>)}
      {data && data.holdings.length === 0 && <div className="empty"><strong>보유한 종목이 없어요</strong><span>주문이 체결되면 여기에 나와요.</span></div>}
      <ul className="side-list">{data?.holdings.map((holding) => <HoldingRow key={holding.code} holding={holding} />)}</ul>
    </>
  );
}

function RecentPanel() {
  const codes = useStore(recentStocks);
  return (
    <>
      <Head title="최근 본 종목">{codes.length > 0 && <button type="button" className="text-button" onClick={() => recentStocks.set([])}>모두 지우기</button>}</Head>
      {codes.length === 0 && <div className="empty"><strong>아직 본 종목이 없어요</strong><span>종목을 열면 여기에 남아요.</span></div>}
      <ul className="side-list">{codes.map((code) => <StockRow key={code} code={code} onRemove={() => recentStocks.set((now) => now.filter((item) => item !== code))} />)}</ul>
    </>
  );
}
