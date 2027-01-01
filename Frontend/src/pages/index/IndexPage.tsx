import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { Link } from "@/components/link";
import { IndicatorButton, IntervalPicker, KindPicker } from "@/chart/ChartToolbar";
import { MarketChart } from "@/chart/MarketChart";
import { chartSettings, patchChart } from "@/chart/settings";
import { Tabs } from "@/components/ui";
import { number, percent, shortWon, signed, toneOf } from "@/lib/format";
import { isIntraday } from "@/lib/intervals";
import { marketSocket } from "@/lib/market-socket";
import { chartInterval } from "@/lib/settings";
import { useStore } from "@/lib/store";
import type { ChartInterval } from "@/lib/types";
import "./index.css";

const INDICES = [{ value: "KOSPI", label: "코스피" }, { value: "KOSDAQ", label: "코스닥" }] as const;
type IndexCode = (typeof INDICES)[number]["value"];

/** 지수의 차트(FE-HOME-08). 지수에는 틱과 거래량이 없다. */
export default function IndexPage() {
  const name = (useParams().name ?? "").toUpperCase();
  const chosen = INDICES.find((item) => item.value === name);
  const navigate = useNavigate();
  const index = useStore(marketSocket.indices).find((item) => item.name === name);
  const title = chosen ? `${chosen.label} ${number(index?.value, 2)} ${percent(index?.change_pct)}` : "지수";
  useEffect(() => {
    document.title = `${title} · Stock Studio`;
    return () => {
      document.title = "Stock Studio";
    };
  }, [title]);

  if (!chosen) {
    return <div className="empty page-problem"><strong>없는 지수예요</strong><span>코스피와 코스닥의 차트를 볼 수 있어요.</span><Link to="/" className="button">홈으로</Link></div>;
  }
  return (
    <div className="index-page">
      <header className="card index-page-head">
        <div className="index-page-top">
          <h1>{chosen.label}</h1>
          <div className={`index-page-value ${toneOf(index?.change_pct)}`}>
            <strong>{number(index?.value, 2)}</strong>
            <span>{signed(index?.change, 2)} ({percent(index?.change_pct)})</span>
          </div>
          <dl className="index-page-amounts">
            <div><dt>오름</dt><dd className="up">{number(index?.up)}</dd></div>
            <div><dt>내림</dt><dd className="down">{number(index?.down)}</dd></div>
            <div><dt>거래대금</dt><dd>{shortWon(index?.value_traded)}</dd></div>
          </dl>
        </div>
        <Tabs<IndexCode> label="지수" value={chosen.value} options={[...INDICES]} onChange={(next) => void navigate(`/index/${next.toLowerCase()}`)} />
      </header>
      <section className="card index-page-chart" aria-label={`${chosen.label} 차트`}>
        <IndexChart key={chosen.value} code={chosen.value} />
      </section>
    </div>
  );
}

function IndexChart({ code }: { code: IndexCode }) {
  const saved = useStore(chartInterval);
  const [interval, setInterval] = useState<ChartInterval>(saved === "tick" ? "5m" : saved);
  const settings = useStore(chartSettings);
  return (
    <MarketChart
      code={code} interval={interval} untitled
      toolbar={(
        <div className="chart-toolbar">
          <IntervalPicker value={interval} onChange={setInterval} tick={false} />
          <KindPicker value={settings.kind} onChange={(kind) => patchChart({ kind })} />
          <IndicatorButton value={settings.indicators} onChange={(indicators) => patchChart({ indicators })} />
          {isIntraday(interval) && (
            <button type="button" className="toolbar-button" aria-pressed={settings.extended} title="장 시작 전(08:00~09:00)과 장 마감 뒤(15:40~20:00)의 봉" onClick={() => patchChart({ extended: !settings.extended })}>장 전후</button>
          )}
          <span className="grow" />
          <button type="button" className="toolbar-button" aria-pressed={settings.legend} title="차트 위의 값 보이기" onClick={() => patchChart({ legend: !settings.legend })}>범례</button>
        </div>
      )}
    />
  );
}
