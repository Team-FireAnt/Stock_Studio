import { Link } from "react-router";
import { InfoTip, Problem, Skeleton } from "@/components/ui";
import { number, percent, shares, short, shortWon, toneOf, won } from "@/lib/format";
import { useQuery } from "@/lib/query";
import { api } from "@/lib/api";
import { useLiveStock } from "@/lib/stocks";
import type { ThemesAnswer } from "@/lib/types";
import { useStockDetail } from "@/stock/detail";

/** 시세 표와 회사 정보(FE-STOCK-08). */
export function InfoTab({ code }: { code: string }) {
  const live = useLiveStock(code);
  const query = useStockDetail(code);
  const detail = query.data;
  if (!detail && query.error) return <section className="card"><Problem error={query.error} onRetry={() => void query.reload()} /></section>;
  const base = live?.prev_close ?? null;
  const price = (value: number | null | undefined) => <dd className={base && value != null ? toneOf(value - base) : ""}>{won(value)}</dd>;
  const company = detail?.company;
  return (
    <div className="info-tab">
      <section className="card card-pad">
        <h2>오늘 시세</h2>
        {!detail ? <Skeleton rows={8} /> : (
          <>
            <dl className="kv info-list">
              <dt>전일 종가</dt><dd>{won(base)}</dd>
              <dt>시가</dt>{price(detail.open)}
              <dt>고가</dt>{price(detail.high)}
              <dt>저가</dt>{price(detail.low)}
              <dt>상한가</dt><dd className="up">{won(detail.upper_limit)}</dd>
              <dt>하한가</dt><dd className="down">{won(detail.lower_limit)}</dd>
              <dt>거래량</dt><dd>{shares(live?.volume)}</dd>
              <dt>전일 거래량</dt><dd>{shares(detail.prev_volume)}</dd>
              <dt>거래대금</dt><dd>{shortWon(live?.value)}</dd>
            </dl>
            <Between label="오늘 움직인 폭" low={detail.low} high={detail.high} now={live?.price ?? null} />
            <Between label="지난 1년" low={detail.low_52w} high={detail.high_52w} now={live?.price ?? null} />
          </>
        )}
      </section>
      <div className="info-side">
        <section className="card card-pad">
          <h2>회사 정보</h2>
          {!detail ? <Skeleton rows={5} /> : (
            <>
              {company?.summary && <p className="soft info-summary">{company.summary}</p>}
              <dl className="kv info-list">
                <dt>시가총액 <InfoTip>상장 주식 수에 지금 가격을 곱한 값이에요.</InfoTip></dt><dd>{shortWon(detail.market_cap)}</dd>
                <dt>상장 주식 수</dt><dd>{detail.listed_shares === null ? "–" : `${short(detail.listed_shares)}주`}</dd>
                <dt>업종</dt><dd>{company?.sector ?? "–"}</dd>
                <dt>대표</dt><dd>{company?.ceo ?? "–"}</dd>
                <dt>세운 날</dt><dd>{company?.founded ?? "–"}</dd>
                <dt>홈페이지</dt><dd>{company?.homepage ? <a className="link" href={company.homepage} target="_blank" rel="noreferrer">{company.homepage.replace(/^https?:\/\//, "")}</a> : "–"}</dd>
              </dl>
              {company === null && <p className="muted small-text">회사 정보를 주는 곳이 아직 없어요.</p>}
            </>
          )}
        </section>
        <ThemesCard code={code} />
      </div>
    </div>
  );
}

/** 낮은 값과 높은 값 사이에서 지금 어디쯤인지. */
function Between({ label, low, high, now }: { label: string; low: number | null; high: number | null; now: number | null }) {
  const at = low !== null && high !== null && now !== null && high > low ? Math.min(100, Math.max(0, ((now - low) / (high - low)) * 100)) : null;
  return (
    <div className="between">
      <span className="muted small-text">{label}</span>
      <div className="between-bar">{at !== null && <i style={{ left: `${at}%` }} />}</div>
      <div className="row small-text"><span>{number(low)}</span><span className="grow" /><span>{number(high)}</span></div>
    </div>
  );
}

/** 이 종목이 든 테마와, 오늘 그 테마의 평균. */
export function ThemesCard({ code }: { code: string }) {
  const detail = useStockDetail(code).data;
  const themes = useQuery<ThemesAnswer>("/api/themes", () => api.get<ThemesAnswer>("/api/themes"), { every: 20_000 }).data?.themes;
  if (!detail) return null;
  return (
    <section className="card card-pad">
      <h2>테마 <InfoTip>같은 테마에 든 종목들의 오늘 등락률을 평균 냈어요.</InfoTip></h2>
      {detail.themes === null ? <p className="muted">이 종목의 테마를 아직 몰라요.</p> : detail.themes.length === 0 ? <p className="muted">이 종목이 든 테마가 없어요.</p> : (
        <ul className="theme-rows">
          {detail.themes.map((theme) => {
            const now = themes?.find((item) => item.id === theme.id);
            return (
              <li key={theme.id}>
                <Link to={`/?theme=${theme.id}`}>
                  <b>{theme.name}</b>
                  <span className="muted">{now ? `오름 ${now.up} · 내림 ${now.down}` : ""}</span>
                  <span className="grow" />
                  <b className={toneOf(now?.change_pct)}>{percent(now?.change_pct)}</b>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
