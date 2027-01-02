import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { Link } from "@/components/link";
import { ChartToolbar } from "@/chart/ChartToolbar";
import { MarketChart } from "@/chart/MarketChart";
import { useChartLayers } from "@/chart/useLayer";
import { Icon } from "@/components/Icon";
import { PanelEditor, PanelGrid, usePanelLayout, type PanelInfo, type PanelWidth, type SavedLayouts } from "@/components/PanelGrid";
import type { PanelLayout } from "@/components/panelLayout";
import { Star } from "@/components/stock";
import { Avatar, InfoTip, Problem, Tabs, useSize } from "@/components/ui";
import { number, percent, short, shortWon, signedWon, toneOf } from "@/lib/format";
import { chartInterval, visitStock } from "@/lib/settings";
import { marketLabel, useLiveStock } from "@/lib/stocks";
import { createSavedStore, useStore } from "@/lib/store";
import type { LevelLine } from "@/chart/model";
import { CommunityPanel, CommunityTab } from "@/stock/Community";
import { useStockDetail } from "@/stock/detail";
import { NewsList, NewsPanel } from "@/stock/News";
import { OrderbookTable, useOrderbook } from "@/stock/Orderbook";
import { createOrderHint, OrderPanel } from "@/stock/OrderPanel";
import { PriceVolumePanel, StrengthPanel } from "@/stock/StatPanels";
import { TapePanel } from "@/stock/TapePanel";
import { useAccount } from "@/strategy/account";
import { AnalysisTab } from "./AnalysisTab";
import { FlowTab } from "./FlowTab";
import { InfoTab } from "./InfoTab";
import "./stock.css";

const TABS = [
  { value: "chart", label: "차트·주문" }, { value: "info", label: "종목 정보" }, { value: "news", label: "뉴스·공시" },
  { value: "flow", label: "거래 현황" }, { value: "analysis", label: "분석" }, { value: "community", label: "커뮤니티" },
] as const;
type TabId = (typeof TABS)[number]["value"];

export default function StockPage() {
  const params = useParams();
  const code = (params.symbol ?? "").toUpperCase();
  const tab: TabId = TABS.find((item) => item.value === params.tab)?.value ?? "chart";
  const navigate = useNavigate();
  const stock = useLiveStock(code);
  const [editing, setEditing] = useState(false);
  const go = (next: TabId) => void navigate(`/stock/${code}${next === "chart" ? "" : `/${next}`}`, { replace: false });

  useEffect(() => {
    if (stock) visitStock(code);
  }, [code, stock !== null && stock !== undefined]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => setEditing(false), [code, tab]);
  const title = stock ? `${stock.name} ${number(stock.price)}원 ${percent(stock.change_pct)}` : code;
  useEffect(() => {
    document.title = `${title} · Stock Studio`;
    return () => {
      document.title = "Stock Studio";
    };
  }, [title]);

  if (stock === null) {
    return <div className="empty page-problem"><strong>{code} 종목을 찾지 못했어요</strong><span>코드를 다시 확인하거나, 위의 검색에서 이름으로 찾아 주세요.</span><Link to="/" className="button">홈으로</Link></div>;
  }
  const change = stock?.price != null && stock.prev_close ? stock.price - stock.prev_close : null;
  return (
    <div className="stock-page">
      <header className="card stock-head">
        <div className="stock-head-top">
          <Avatar code={code} name={stock?.name ?? code} size={40} />
          <div className="stock-title">
            <h1>{stock?.name ?? code}</h1>
            <small className="muted">{code}{stock && ` · ${marketLabel(stock.market)}`}</small>
          </div>
          <Star code={code} />
          <div className={`stock-price ${toneOf(stock?.change_pct)}`}>
            <strong>{number(stock?.price)}<small>원</small></strong>
            <span>{signedWon(change)} ({percent(stock?.change_pct)})</span>
          </div>
          <dl className="stock-amounts">
            <div><dt>거래대금</dt><dd>{shortWon(stock?.value)}</dd></div>
            <div><dt>거래량</dt><dd>{stock?.volume == null ? "–" : `${short(stock.volume)}주`}</dd></div>
          </dl>
          <span className="grow" />
          <Link to={`/strategies/new?code=${code}`} className="button"><Icon name="plus" size={18} /> 전략 만들기</Link>
        </div>
        <StockThemes code={code} />
        <div className="stock-head-tabs">
          <Tabs label="종목 화면" value={tab} options={[...TABS]} onChange={go} />
          <span className="grow" />
          {tab === "chart" && <button type="button" className="button edit-panels" aria-pressed={editing} onClick={() => setEditing((now) => !now)}><Icon name="layout" size={18} /> {editing ? "편집 끝내기" : "패널 편집"}</button>}
        </div>
      </header>
      {tab === "chart" && <ChartTab key={code} code={code} editing={editing} onEditing={setEditing} onTab={go} />}
      {tab === "info" && <InfoTab code={code} />}
      {tab === "news" && <NewsTab code={code} />}
      {tab === "flow" && <FlowTab key={code} code={code} />}
      {tab === "analysis" && <AnalysisTab key={code} code={code} />}
      {tab === "community" && <CommunityTab key={code} code={code} />}
    </div>
  );
}

const THEMES_SHOWN = 3;

/** 머리에 작게 보이는 테마(FE-STOCK-01). 모르거나 없으면 자리를 두지 않는다. */
function StockThemes({ code }: { code: string }) {
  const themes = useStockDetail(code).data?.themes;
  if (!themes?.length) return null;
  const more = themes.length - THEMES_SHOWN;
  return (
    <div className="stock-themes" aria-label="이 종목이 든 테마">
      {themes.slice(0, THEMES_SHOWN).map((theme) => <Link key={theme.id} to={`/?theme=${theme.id}`} className="badge">{theme.name}</Link>)}
      {more > 0 && <Link to={`/stock/${code}/info`} className="badge" aria-label={`테마 ${more}개 더 보기`}>+{more}</Link>}
    </div>
  );
}

function NewsTab({ code }: { code: string }) {
  return (
    <div className="two-cards">
      <section className="card card-pad"><h2>뉴스</h2><NewsList kind="news" code={code} all /></section>
      <section className="card card-pad">
        <h2>공시 <InfoTip>금융감독원 전자공시(DART)의 공시예요. 제목을 누르면 원문이 새 창에서 열려요.</InfoTip></h2>
        <NewsList kind="disclosures" code={code} all />
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ 차트·주문

const PANEL_IDS = ["chart", "book", "order", "tape", "community", "news", "price-volume", "strength"] as const;
type PanelId = (typeof PANEL_IDS)[number];

const column = (size: number, ...panels: [PanelId, number][]) => ({ size, panels: panels.map(([id, share]) => ({ id, size: share })) });
const DEFAULTS: Record<PanelWidth, PanelLayout<PanelId>> = {
  wide: [{ height: null, columns: [column(52, ["chart", 75], ["tape", 25]), column(24.8, ["book", 75], ["community", 25]), column(29.6, ["order", 75], ["news", 25])] }],
  middle: [
    { height: 460, columns: [column(64, ["chart", 1]), column(36, ["order", 1])] },
    { height: 520, columns: [column(30, ["book", 1]), column(34, ["tape", 1]), column(36, ["news", 50], ["community", 50])] },
  ],
  narrow: [
    { height: 460, columns: [column(1, ["chart", 1])] },
    { height: 590, columns: [column(46, ["book", 1]), column(54, ["order", 1])] },
    { height: 320, columns: [column(1, ["tape", 1]), column(1, ["community", 1])] },
    { height: 320, columns: [column(1, ["news", 1])] },
  ],
};
/** 호가 10단과 주문 창이 잘리지 않는 높이. */
const LEAST: Partial<Record<PanelId, number>> = { chart: 540, book: 540, order: 540, tape: 290, community: 290, news: 290 };

const savedLayouts = createSavedStore<SavedLayouts<PanelId>>("stock:layout", {});

function ChartTab({ code, editing, onEditing, onTab }: { code: string; editing: boolean; onEditing: (editing: boolean) => void; onTab: (tab: TabId) => void }) {
  const [box, size] = useSize<HTMLDivElement>();
  const width: PanelWidth = size.width >= 1000 ? "wide" : size.width >= 860 ? "middle" : "narrow";
  const { layout, save } = usePanelLayout(savedLayouts, width, DEFAULTS, PANEL_IDS);
  const [hint] = useState(createOrderHint);
  usePrefill(code, hint);

  const panels: Record<PanelId, PanelInfo> = {
    chart: { title: "차트", least: LEAST.chart, render: () => <ChartPanel code={code} /> },
    book: { title: "호가", least: LEAST.book, render: () => <BookPanel code={code} onPrice={(price) => hint.set({ price, at: Date.now() })} /> },
    order: { title: "주문", least: LEAST.order, render: () => <OrderPanel code={code} hint={hint} /> },
    tape: { title: "체결", least: LEAST.tape, render: () => <TapePanel code={code} /> },
    community: { title: "커뮤니티", least: LEAST.community, render: () => <CommunityPanel code={code} onAll={() => onTab("community")} /> },
    news: { title: "뉴스·공시", least: LEAST.news, render: () => <NewsPanel code={code} onAll={() => onTab("news")} /> },
    "price-volume": { title: "가격대별 거래량", render: () => <PriceVolumePanel code={code} /> },
    strength: { title: "체결강도", render: () => <StrengthPanel code={code} /> },
  };

  return (
    <div ref={box} className="stock-panels">
      {editing && <PanelEditor layout={layout} onLayout={save} panels={panels} onDone={() => onEditing(false)} />}
      {size.width > 0 && <PanelGrid layout={layout} onLayout={save} panels={panels} editing={editing} height={0} />}
    </div>
  );
}

/** 내 투자의 매수·매도 단추로 왔으면 주문 창을 채운다. 주소에서는 지워 다시 채워지지 않게 한다. */
function usePrefill(code: string, hint: ReturnType<typeof createOrderHint>) {
  const [search, setSearch] = useSearchParams();
  const account = useAccount().data;
  const side = search.get("order");
  useEffect(() => {
    if (side !== "buy" && side !== "sell") return;
    const wanted = Number(search.get("shares"));
    const held = account?.holdings.find((item) => item.code === code)?.orderable_shares ?? null;
    hint.set({ side, shares: side === "sell" ? (wanted > 0 ? wanted : held) : null, at: Date.now() });
    setSearch((now) => {
      now.delete("order");
      now.delete("shares");
      return now;
    }, { replace: true });
  }, [side]); // eslint-disable-line react-hooks/exhaustive-deps
}

const NO_LEVELS: LevelLine[] = [];

function ChartPanel({ code }: { code: string }) {
  const interval = useStore(chartInterval);
  const layers = useChartLayers(code);
  const account = useAccount().data;
  const holding = account?.holdings.find((item) => item.code === code);
  const average = holding?.avg_price ?? null;
  const levels = useMemo<LevelLine[]>(() => (average === null ? NO_LEVELS : [{ value: average, color: "gray", unit: "원", pane: "", dashed: true, label: true, title: "내 평균" }]), [average]);
  return (
    <MarketChart
      code={code} interval={interval} layers={layers} levels={levels} drawable
      toolbar={<ChartToolbar code={code} interval={interval} onInterval={(next) => chartInterval.set(next)} />}
    />
  );
}

function BookPanel({ code, onPrice }: { code: string; onPrice: (price: number) => void }) {
  const live = useLiveStock(code);
  const detail = useStockDetail(code).data;
  const { book, error } = useOrderbook(code);
  const marks = useMemo(
    () => ({ prevClose: live?.prev_close, current: live?.price, high: detail?.high, low: detail?.low, upper: detail?.upper_limit, lower: detail?.lower_limit }),
    [live?.prev_close, live?.price, detail],
  );
  return (
    <div className="book-panel">
      <h2>호가</h2>
      {error && !book ? <Problem error={error} /> : <OrderbookTable book={book} marks={marks} onPrice={onPrice} />}
    </div>
  );
}
