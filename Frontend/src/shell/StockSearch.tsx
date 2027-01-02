import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "@/components/Icon";
import { Star, StockName } from "@/components/stock";
import { Problem, Skeleton } from "@/components/ui";
import { api, withParams } from "@/lib/api";
import { number, percent, toneOf } from "@/lib/format";
import { useQuery } from "@/lib/query";
import { recentSearches, rememberSearch } from "@/lib/settings";
import { nameOf, rememberStocks, useStocks } from "@/lib/stocks";
import { createStore, useStore } from "@/lib/store";
import type { RankingAnswer, Stock } from "@/lib/types";

// 종목을 찾는 창 하나를 모든 화면이 함께 쓴다(FE-SHELL-02, FE-SHELL-03).

interface Request {
  title: string;
  /** Enter를 눌렀을 때 하는 일의 이름. */
  action: string;
  exclude: string[];
  answer: (stock: Stock | null) => void;
  /** 여러 종목을 고르는 창이면 처음에 골라져 있는 종목과 고를 수 있는 수. 하나를 골라도 창이 닫히지 않는다. */
  many?: { chosen: string[]; limit: number; done: (codes: string[]) => void };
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
/** 창을 열어 종목을 여럿 고르게 한다. 고를 때마다 닫히지 않고, 닫으면 그때까지 고른 종목을 고른 순서대로 준다. */
export function pickStocks(options: { title: string; action?: string; chosen: string[]; limit: number }): Promise<string[]> {
  return new Promise((resolve) => {
    request.get()?.answer(null);
    const close = (codes: string[]) => {
      request.set(null);
      resolve(codes);
    };
    request.set({
      title: options.title, action: options.action ?? "고르기", exclude: [], answer: () => close(options.chosen),
      many: { chosen: options.chosen, limit: options.limit, done: close },
    });
  });
}
export const isPicking = () => request.get() !== null;

export function StockSearchHost() {
  const now = useStore(request);
  return now ? <SearchDialog key={now.title} {...now} /> : null;
}

const RESULTS = 20;

function SearchDialog({ title, action, exclude, answer, many }: Request) {
  const [chosen, setChosen] = useState<string[]>(many?.chosen ?? []);
  const full = many !== undefined && chosen.length >= many.limit;
  const close = () => {
    if (!many) return answer(null);
    // 최근 검색에는 닫을 때 넣는다. 고르는 동안 넣으면 목록의 줄이 밀려서 다른 종목이 눌린다.
    for (const code of chosen) if (!many.chosen.includes(code)) rememberSearch(code);
    many.done(chosen);
  };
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
  useStocks(chosen);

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
  const reasonNot = (stock: Stock): string | null => {
    if (stock.price === null) return "시세가 없어서 고를 수 없어요";
    if (exclude.includes(stock.code) || chosen.includes(stock.code)) return "선택됨"; // 뺄 때는 위의 이름표에서 뺀다
    return full ? `${many.limit}개까지 고를 수 있어요` : null;
  };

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
    if (!many) {
      rememberSearch(stock.code);
      return answer(stock);
    }
    setChosen((now) => (now.includes(stock.code) ? now : [...now, stock.code]));
    field.current?.focus();
    field.current?.select(); // 이어서 치면 앞의 글자를 갈아 쓴다
  };

  return createPortal(
    <div className="backdrop" data-popover="" onPointerDown={(event) => event.target === event.currentTarget && close()}>
      <div
        ref={box} className="dialog search-dialog" role="dialog" aria-modal="true" aria-label={title}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.stopPropagation();
            close();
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
          <button type="button" className="icon-button" aria-label={text ? "지우기" : "닫기"} onClick={() => (text ? clear() : close())}><Icon name="close" size={18} /></button>
        </div>
        {many && (
          <div className="search-chosen" aria-label="고른 종목">
            <span className="muted small-text">고른 종목 {chosen.length}/{many.limit}</span>
            {chosen.length === 0 && <span className="faint small-text">아래에서 눌러 골라요.</span>}
            {chosen.map((code) => (
              <span key={code} className="chip small">{nameOf(code)}<button type="button" aria-label={`${nameOf(code)} 빼기`} onClick={() => setChosen((now) => now.filter((item) => item !== code))}><Icon name="close" size={14} /></button></span>
            ))}
          </div>
        )}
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
                    {!many && <Star code={stock.code} />}
                  </div>
                );
              })}
            </div>
          ))}
        </div>
        <div className="search-foot"><span><kbd>↑</kbd><kbd>↓</kbd> 옮기기</span><span><kbd>Enter</kbd> {action}</span><span><kbd>Esc</kbd> 닫기</span>{many && <><span className="grow" /><button type="button" className="button primary small" onClick={close}>{chosen.length}종목 고르기 끝</button></>}</div>
      </div>
    </div>,
    document.body,
  );
}
