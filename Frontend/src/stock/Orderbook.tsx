import { memo, useCallback, useEffect, useMemo, useState } from "react";
import { classes } from "@/components/ui";
import { api } from "@/lib/api";
import { timeLabel } from "@/lib/clock";
import { number, percent, toneOf } from "@/lib/format";
import { marketSocket, useOrderbookFeed } from "@/lib/market-socket";
import type { Orderbook as Book } from "@/lib/types";

// 매도 물량은 파란 글씨와 막대, 매수 물량은 빨간 글씨와 막대다(FE-STOCK-04).

/** 실시간 호가. 연결된 뒤 첫 호가가 오기 전까지는 서버에 물어본 것을 보여 준다. */
export function useOrderbook(code: string | null): { book: Book | null; error: unknown } {
  const [state, setState] = useState<{ code: string | null; book: Book | null; error: unknown }>({ code, book: null, error: null });
  useOrderbookFeed(code, useCallback((book: Book) => setState({ code: book.code, book, error: null }), []));
  useEffect(() => {
    if (!code) return;
    let alive = true;
    const read = () => api.get<Book>("/api/orderbook", { code }).then(
      (book) => alive && setState((now) => (now.code === code && now.book && (now.book.t ?? 0) >= (book.t ?? 0) ? now : { code, book, error: null })),
      (error: unknown) => alive && setState((now) => (now.code === code && now.book ? now : { code, book: null, error })),
    );
    void read();
    const stop = marketSocket.onReconnect(() => void read());
    return () => {
      alive = false;
      stop();
    };
  }, [code]);
  return state.code === code ? state : { book: null, error: null };
}

export interface BookMarks {
  prevClose?: number | null; current?: number | null; high?: number | null; low?: number | null; open?: number | null;
  upper?: number | null; lower?: number | null;
}

interface Row { side: "ask" | "bid"; price: number | null; size: number | null }

function rowsOf(book: Book, levels: number): Row[] {
  const pad = (list: [number, number][] | null, side: Row["side"]): Row[] =>
    Array.from({ length: levels }, (_, index) => ({ side, price: list?.[index]?.[0] ?? null, size: list?.[index]?.[1] ?? null }));
  return [...pad(book.asks, "ask").reverse(), ...pad(book.bids, "bid")];
}

export const OrderbookTable = memo(function OrderbookTable({ book, levels = 10, marks = {}, onPrice, showChange = true }: {
  book: Book | null; levels?: number; marks?: BookMarks; onPrice?: (price: number) => void; showChange?: boolean;
}) {
  const rows = useMemo(() => (book ? rowsOf(book, levels) : []), [book, levels]);
  const largest = Math.max(1, ...rows.map((row) => row.size ?? 0));
  if (!book) return <div className="book skeleton-book">{Array.from({ length: levels * 2 }, (_, index) => <span key={index} />)}</div>;
  if (book.asks === null && book.bids === null) {
    return <div className="empty"><strong>호가가 없어요</strong><span>이 종목의 호가를 아직 받지 못했어요.</span></div>;
  }
  const base = marks.prevClose;
  return (
    <div className="book" role="table" aria-label="호가">
      <div className="book-head" role="row"><span role="columnheader">매도</span><span role="columnheader">가격</span><span role="columnheader">매수</span></div>
      <div className="book-rows" role="rowgroup">
        {rows.map((row, index) => {
          const change = row.price !== null && base ? ((row.price - base) / base) * 100 : null;
          const tags = row.price === null ? [] : [
            row.price === marks.upper && "상한", row.price === marks.lower && "하한", row.price === marks.high && "고가", row.price === marks.low && "저가",
          ].filter(Boolean);
          const bar = row.size === null ? 0 : (row.size / largest) * 100;
          const size = row.size === null ? null : <><i style={{ width: `${bar}%` }} /><b>{number(row.size)}</b></>;
          const tag = tags.length > 0 && <em>{tags.join("·")}</em>; // 잔량이 없는 쪽에 적어 등락률과 겹치지 않는다
          const cells = (
            <>
              <span className="book-size ask" role="cell">{row.side === "ask" ? size : tag}</span>
              <span className={classes("book-price", toneOf(change))} role="cell">
                <b>{row.price === null ? "" : number(row.price)}</b>
                {showChange && change !== null && <small>{percent(change)}</small>}
              </span>
              <span className="book-size bid" role="cell">{row.side === "bid" ? size : tag}</span>
            </>
          );
          const name = classes("book-row", row.side, row.price !== null && row.price === marks.current && "current");
          return onPrice && row.price !== null
            ? <button key={index} type="button" role="row" className={name} title="누르면 주문 가격에 들어가요" onClick={() => onPrice(row.price!)}>{cells}</button>
            : <div key={index} role="row" className={name}>{cells}</div>;
        })}
      </div>
      <div className="book-foot"><b>{number(book.total_ask)}</b><span className="muted">합계{book.t ? ` · ${timeLabel(book.t, true)}` : ""}</span><b>{number(book.total_bid)}</b></div>
    </div>
  );
});
