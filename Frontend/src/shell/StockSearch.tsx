import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "@/components/Icon";
import { Star, StockName } from "@/components/stock";
import { Problem, Skeleton } from "@/components/ui";
import { api, withParams } from "@/lib/api";
import { number, percent, toneOf } from "@/lib/format";
import { useQuery } from "@/lib/query";
import { recentSearches, rememberSearch } from "@/lib/settings";
import { rememberStocks, useStocks } from "@/lib/stocks";
import { createStore, useStore } from "@/lib/store";
import type { RankingAnswer, Stock } from "@/lib/types";

// 종목을 찾는 창 하나를 모든 화면이 함께 쓴다(FE-SHELL-02, FE-SHELL-03).

interface Request {
  title: string;
  /** Enter를 눌렀을 때 하는 일의 이름. */
  action: string;
  exclude: string[];
  answer: (stock: Stock | null) => void;
}
const request = createStore<Request | null>(null);

/** 창을 열어 종목 하나를 고르게 한다. 닫으면 null을 준다. */
export function pickStock(options: { title?: string; action?: string; exclude?: string[] } = {}): Promise<Stock | null> {
  return new Promise((resolve) => {
    request.get()?.answer(null);
    request.set({
      title: options.title ?? "종목 검색", action: options.action ?? "고르기", exclude: options.exclude ?? [],
      answer: (stock) => {
        request.set(null);
        resolve(stock);
      },
    });
  });
}
export const isPicking = () => request.get() !== null;

export function StockSearchHost() {
  const now = useStore(request);
  return now ? <SearchDialog key={now.title} {...now} /> : null;
}

const RESULTS = 20;

function SearchDialog({ title, action, exclude, answer }: Request) {
  const [text, setText] = useState("");
  const [wanted, setWanted] = useState("");
  const [picked, setPicked] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const recent = useStore(recentSearches);
  const query = text.trim();

  useEffect(() => {
    const timer = setTimeout(() => setWanted(query), 90);
    return () => clearTimeout(timer);
  }, [query]);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    return () => before?.focus?.();
  }, []);

  const found = useQuery<{ stocks: Stock[] }>(
    wanted ? withParams("/api/stocks/search", { q: wanted, limit: RESULTS }) : null,
    async () => {
      const result = await api.get<{ stocks: Stock[] }>("/api/stocks/search", { q: wanted, limit: RESULTS });
      rememberStocks(result.stocks);
      return result;
    },
    { fresh: 10_000 },
  );
  const top = useQuery<RankingAnswer>(query ? null : "/api/ranking?by=value&limit=5", () => api.get<RankingAnswer>("/api/ranking", { by: "value", limit: 5 }), { fresh: 30_000 });
  const known = useStocks(recent);

  // 찾는 동안에는 앞의 결과를 그대로 둬서 목록이 깜빡이지 않게 한다.
  const last = useRef<Stock[]>([]);
  if (found.data) last.current = found.data.stocks;
  const results = query ? (found.data?.stocks ?? last.current) : [];

  const sections = useMemo(() => {
    if (query) return [{ title: "", stocks: results }];
    const seen = recent.map((code) => known.get(code)).filter((stock): stock is Stock => !!stock);
    const busiest: Stock[] = top.data?.rows ?? []; // 최근에 찾은 종목이어도 빼지 않는다. 빼면 상위 5개가 아니다(FE-SHELL-02)
    return [{ title: "최근 검색", stocks: seen }, { title: "거래대금 상위", stocks: busiest }].filter((section) => section.stocks.length > 0);
  }, [query, results, recent, known, top.data]);
  const all = sections.flatMap((section) => section.stocks);
  const reasonNot = (stock: Stock): string | null => (stock.price === null ? "시세가 없어서 고를 수 없어요" : exclude.includes(stock.code) ? "이미 골랐어요" : null);

  useEffect(() => setPicked(0), [wanted]);
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [picked]);

  const clear = () => {
    setText("");
    field.current?.focus();
  };
  const choose = (stock: Stock | undefined) => {
    if (!stock || reasonNot(stock)) return;
    rememberStocks([stock]);
    rememberSearch(stock.code);
    answer(stock);
  };

  return createPortal(
    <div className="backdrop" data-popover="" onPointerDown={(event) => event.target === event.currentTarget && answer(null)}>
      <div
        ref={box} className="dialog search-dialog" role="dialog" aria-modal="true" aria-label={title}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.stopPropagation();
            answer(null);
          } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            const step = event.key === "ArrowDown" ? 1 : -1;
            setPicked((now) => (all.length ? (now + step + all.length) % all.length : 0));
          } else if (event.key === "Enter" && !event.nativeEvent.isComposing) {
            event.preventDefault();
            // 결과가 아직 앞의 글자의 것이면 고르지 않는다.
            if (!query || wanted === query) choose(all[picked]);
          }
        }}
      >
        <div className="search-input">
          <Icon name="search" size={20} />
          <input
            ref={field} autoFocus value={text} onChange={(event) => setText(event.target.value)} placeholder="종목 이름, 초성, 코드" aria-label={title}
            role="combobox" aria-expanded="true" aria-controls="stock-results" autoComplete="off" spellCheck={false}
          />
          <button type="button" className="icon-button" aria-label={text ? "지우기" : "닫기"} onClick={() => (text ? clear() : answer(null))}><Icon name="close" size={18} /></button>
        </div>
        <div ref={list} id="stock-results" role="listbox" className="search-results">
          {query && found.error !== null && results.length === 0 && <Problem error={found.error} onRetry={() => void found.reload()} />}
          {query && found.data && found.data.stocks.length === 0 && (
            <div className="empty"><strong>찾은 종목이 없어요</strong><span>이름의 일부나 초성, 종목 코드로 찾아 보세요.</span></div>
          )}
          {!query && all.length === 0 && (top.loading ? <Skeleton rows={5} height={40} /> : <div className="empty"><strong>종목을 찾아 보세요</strong><span>이름, 초성, 종목 코드로 찾아요.</span></div>)}
          {sections.map((section) => (
            <div key={section.title}>
              {section.title && <h3 className="search-title">{section.title}</h3>}
              {section.stocks.map((stock) => {
                const index = all.indexOf(stock);
                const reason = reasonNot(stock);
                return (
                  <div
                    key={stock.code} role="option" aria-selected={index === picked} aria-disabled={reason !== null} className="search-row"
                    onPointerMove={() => setPicked(index)} onClick={() => choose(stock)}
                  >
                    <StockName code={stock.code} name={stock.name} market={stock.market} query={query} />
                    <span className="grow" />
                    {reason ? <span className="muted">{reason}</span> : (
                      <span className="price-change">
                        <strong>{number(stock.price)}</strong>
                        <small className={toneOf(stock.change_pct)}>{percent(stock.change_pct)}</small>
                      </span>
                    )}
                    <Star code={stock.code} />
                  </div>
                );
              })}
            </div>
          ))}
        </div>
        <div className="search-foot"><span><kbd>↑</kbd><kbd>↓</kbd> 옮기기</span><span><kbd>Enter</kbd> {action}</span><span><kbd>Esc</kbd> 닫기</span></div>
      </div>
    </div>,
    document.body,
  );
}
