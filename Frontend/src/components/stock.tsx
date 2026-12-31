import { memo, type ReactNode } from "react";
import { number, percent, toneOf } from "@/lib/format";
import { matchRange } from "@/lib/hangul";
import { marketLabel, nameOf } from "@/lib/stocks";
import type { Stock } from "@/lib/types";
import { useRequireLogin } from "@/lib/user";
import { toggleWatch, useWatchlist } from "@/lib/watchlist";
import { Icon } from "./Icon";
import { Avatar } from "./ui";

// 종목의 이름, 별, 현재가처럼 여러 화면에 똑같이 나오는 것.

/** 찾은 글자를 굵게 보여 준다. */
export function Highlight({ text, query }: { text: string; query?: string }) {
  const range = query ? matchRange(text, query) : null;
  if (!range) return <>{text}</>;
  return <>{text.slice(0, range[0])}<mark>{text.slice(...range)}</mark>{text.slice(range[1])}</>;
}

export const StockName = memo(function StockName({ code, name, market, size = 32, query, sub }: {
  code: string; name?: string | null; market?: string | null; size?: number; query?: string; sub?: ReactNode;
}) {
  const label = name ?? nameOf(code);
  return (
    <span className="stock-name">
      <Avatar code={code} name={label} size={size} />
      <span className="names">
        <strong title={label}><Highlight text={label} query={query} /></strong>
        <small>{sub ?? <>{marketLabel(market)} {query && code.startsWith(query.toUpperCase()) ? <mark>{code}</mark> : code}</>}</small>
      </span>
    </span>
  );
});

export function Star({ code, size = 18 }: { code: string; size?: number }) {
  const { codes } = useWatchlist();
  const requireLogin = useRequireLogin();
  const on = codes.includes(code);
  return (
    <button
      type="button" className="star" aria-pressed={on} aria-label={on ? "관심 종목에서 빼기" : "관심 종목에 넣기"}
      onClick={(event) => {
        event.preventDefault();
        event.stopPropagation();
        if (requireLogin()) void toggleWatch(code);
      }}
    >
      <Icon name="star" size={size} fill={on ? "currentColor" : "none"} />
    </button>
  );
}

export function PriceAndChange({ stock }: { stock: Stock | null | undefined }) {
  return (
    <span className="price-change">
      <strong>{number(stock?.price)}</strong>
      <small className={toneOf(stock?.change_pct)}>{percent(stock?.change_pct)}</small>
    </span>
  );
}
