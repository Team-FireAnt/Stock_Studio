import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { Icon } from "@/components/Icon";
import { classes, InfoTip, Skeleton } from "@/components/ui";
import { useGraph } from "@/graph/data";
import { KnowledgeGraph } from "@/graph/KnowledgeGraph";
import { companyId, supplyPartners } from "@/graph/model";
import { AI_WAIT, api, reasonOf } from "@/lib/api";
import { dayStart, marketState, timeLabel } from "@/lib/clock";
import { number, percent, shares, signedWon, toneOf } from "@/lib/format";
import { josa } from "@/lib/hangul";
import { marketSocket } from "@/lib/market-socket";
import { useLiveStock } from "@/lib/stocks";
import { useStore } from "@/lib/store";
import { useLoginPath, useUser } from "@/lib/user";
import { useStockDetail } from "@/stock/detail";
import { EVENT_LABEL, EventNotes, eventNotes, joinEvents, useEventsSince } from "@/stock/together";
import { ThemesCard } from "./InfoTab";

const ASK_LIMIT = 500; // FE-GRAPH-11
const TODAY_ITEMS = 10; // 종류마다

export function AnalysisTab({ code }: { code: string }) {
  const [center, setCenter] = useState(companyId(code));
  return (
    <div className="analysis-tab">
      <KnowledgeGraph key={code} code={code} onCenter={setCenter} />
      <div className="analysis-below">
        <div className="analysis-side"><Today code={code} /><ThemesCard code={code} /></div>
        <Ask code={code} center={center} />
      </div>
    </div>
  );
}

/** 오늘 시세와 같은 날 있던 뉴스·공시. 왜 움직였는지는 말하지 않는다. */
function Today({ code }: { code: string }) {
  const stock = useLiveStock(code);
  const detail = useStockDetail(code).data;
  const index = useStore(marketSocket.indices).find((item) => item.name === (stock?.market ?? "KOSPI"));
  const day = useStore(marketState)?.day;
  const from = day ? dayStart(day) : null;
  const parts = useEventsSince(code, from, TODAY_ITEMS).data;
  const items = parts ? joinEvents(parts) : [];
  const ratio = stock?.volume != null && detail?.prev_volume ? stock.volume / detail.prev_volume : null;
  const change = stock?.price != null && stock.prev_close ? stock.price - stock.prev_close : null;
  return (
    <section className="card card-pad">
      <h2>오늘 있던 일 <InfoTip>같은 날 있던 일을 시각과 함께 모았어요. 이것 때문에 주가가 움직였다는 뜻은 아니에요.</InfoTip></h2>
      <dl className="kv info-list">
        <dt>{stock?.name ?? code}</dt><dd className={toneOf(change)}>{signedWon(change)} ({percent(stock?.change_pct)})</dd>
        <dt>{index?.name === "KOSDAQ" ? "코스닥" : "코스피"}</dt><dd className={toneOf(index?.change_pct)}>{percent(index?.change_pct)}</dd>
        <dt>거래량 <small className="muted">{shares(stock?.volume)}</small></dt><dd>{ratio === null ? "견줄 날이 없어요" : `어제의 ${number(ratio * 100)}%`}</dd>
      </dl>
      {!parts || from === null ? <Skeleton rows={2} /> : (
        <>
          {items.length > 0 && (
            <ul className="today-items">
              {items.map((item) => (
                <li key={`${item.kind}${item.t}${item.title}`}>
                  <time className="muted">{timeLabel(item.t)}</time><span className="badge">{EVENT_LABEL[item.kind]}</span>
                  {item.link ? <a className="grow" href={item.link} target="_blank" rel="noreferrer">{item.title}</a> : <span className="grow">{item.title}</span>}
                </li>
              ))}
            </ul>
          )}
          <EventNotes notes={eventNotes(parts, items.length, "오늘", from)} />
        </>
      )}
    </section>
  );
}

interface Turn { question: string; answer: string | null; facts: string[]; mode?: string; failed?: boolean }

/** 저장된 시세와 관계에서 찾아 답한다. 예측과 추천은 하지 않는다. */
function Ask({ code, center }: { code: string; center: string }) {
  const user = useUser();
  const login = useLoginPath();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const isHome = center === companyId(code); // 다른 것을 가운데로 옮기면 그 회사 이야기를 권하지 않는다
  const graph = useGraph(companyId(code)).data;
  const partner = isHome && graph ? supplyPartners(graph)[0]?.name : undefined;
  const busy = turns.at(-1)?.answer === null;
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (turns.length) list.current?.scrollTo({ top: list.current.scrollHeight });
  }, [turns]);
  const suggestions = [
    "오늘 시세와 함께 있던 일을 알려 줘", "고가와 저가는 언제 나왔어?", ...(partner ? [`${josa(partner, "과", "와")} 어떤 관계야?`] : []), "언제 거래가 제일 많았어?",
  ];
  const ask = async (question: string) => {
    const asked = question.trim().slice(0, ASK_LIMIT);
    if (!asked || busy) return;
    setText("");
    setTurns((now) => [...now.slice(-19), { question: asked, answer: null, facts: [] }]);
    const finish = (turn: Partial<Turn>) => setTurns((now) => [...now.slice(0, -1), { ...now.at(-1)!, ...turn }]);
    try {
      const { answer, facts, mode } = await api.post<{ answer: string; facts: string[]; mode: string }>("/api/ask", { code, question: asked }, undefined, AI_WAIT);
      finish({ answer, facts: facts ?? [], mode });
    } catch (error) {
      finish({ answer: reasonOf(error), failed: true });
    }
  };
  return (
    <section className="card ask-card">
      <h2>물어보기</h2>
      <div ref={list} className="ask-list" aria-live="polite">
        <p className="soft">저장된 시세와 관계에서 찾아 답해요. 예측이나 추천은 하지 않아요.</p>
        {turns.map((turn, index) => (
          <div key={index} className="ask-turn">
            <p className="ask-question">{turn.question}</p>
            {turn.answer === null ? <span className="spinner" /> : (
              <div className={classes("ask-answer", turn.failed && "up")}>
                <p>{turn.answer}</p>
                {turn.facts.length > 0 && <ul>{turn.facts.map((fact) => <li key={fact}>{fact}</li>)}</ul>}
              </div>
            )}
          </div>
        ))}
        {user && turns.length === 0 && suggestions.map((question) => <button key={question} type="button" className="suggestion" onClick={() => void ask(question)}>{question}</button>)}
        {user === null && <p>물어보려면 <Link className="link" to={login}>로그인</Link>해 주세요.</p>}
      </div>
      <form className="ask-form" onSubmit={(event) => { event.preventDefault(); void ask(text); }}>
        <input className="input" value={text} maxLength={ASK_LIMIT} disabled={!user} placeholder="이 종목에 대해 물어보기" aria-label="이 종목에 대해 물어보기" onChange={(event) => setText(event.target.value)} />
        <button type="submit" className="icon-button" aria-label="보내기" disabled={!text.trim() || busy}><Icon name="send" size={20} /></button>
      </form>
    </section>
  );
}
