import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { Link } from "@/components/link";
import { CodeView } from "@/alchemy/CodePane";
import { MarketChart } from "@/chart/MarketChart";
import { Icon } from "@/components/Icon";
import { classes, confirmAction, Empty, Loaded, Problem, Segmented, Skeleton } from "@/components/ui";
import { api, ApiError, reasonOf, withParams } from "@/lib/api";
import { agoLabel, momentLabel, shortDay } from "@/lib/clock";
import { number, percent, plainPercent, toneOf } from "@/lib/format";
import { quoted } from "@/lib/hangul";
import { MINUTE_INTERVALS } from "@/lib/intervals";
import { usePaged } from "@/lib/paged";
import { invalidate, useQuery } from "@/lib/query";
import { nameOf, useStock, useStocks } from "@/lib/stocks";
import { showToast } from "@/lib/toast";
import type { BacktestListItem, Interval, SharedPost, Strategy } from "@/lib/types";
import { ConditionCards } from "@/strategy/ConditionCards";
import { useStrategies } from "@/strategy/live";
import { useCheckState } from "@/strategy/useCheck";
import { adoptStrategy } from "./StrategyFile";
import { StrategyListButton, usePreviewStock, ViewTabs } from "./shared";
import "@/strategy/strategy.css";
import "./strategies.css";

// 다른 사람들과 전략을 주고받는 곳(FE-STRAT-13~19).

const PAGE = 20;
const TITLE_LIMIT = 60;
const TEXT_LIMIT = 500;
type Kind = "" | "trade" | "chart";

export function SharePage({ postId, writing }: { postId: number | null; writing: number | null }) {
  const navigate = useNavigate();
  const open = writing !== null || postId !== null;
  return (
    <div className="strategy-page share-page">
      <header className="card strategy-head">
        <StrategyListButton current={null} />
        <h1>전략 공유</h1>
        <ViewTabs value="share" id={writing} />
        <span className="grow" />
        {writing === null && <ShareButton />}
      </header>
      <div className={classes("share-grid", open && "open")}>
        <PostList picked={postId} />
        <section className="card share-detail" aria-label={writing ? "글 쓰기" : "공유한 전략"}>
          {open && <button type="button" className="text-button share-back" onClick={() => void navigate("/strategies/share")}><Icon name="left" size={14} /> 목록으로</button>}
          {writing !== null ? <WriteForm key={writing} first={writing} />
            : postId !== null ? <PostDetail key={postId} id={postId} />
              : <Empty title="글을 골라 주세요">다른 사람이 공유한 전략의 조건과 코드를 보고, 내 전략으로 가져올 수 있어요.</Empty>}
        </section>
      </div>
    </div>
  );
}

function ShareButton() {
  const { strategies } = useStrategies();
  const navigate = useNavigate();
  return (
    <button type="button" className="button primary" disabled={strategies.length === 0} title={strategies.length === 0 ? "공유할 전략을 먼저 만들어 주세요" : undefined} onClick={() => void navigate(`/strategies/${strategies[0].id}/share`)}>
      <Icon name="share" size={17} /> 내 전략 공유하기
    </button>
  );
}

// ------------------------------------------------------------------ 목록

function PostList({ picked }: { picked: number | null }) {
  const [kind, setKind] = useState<Kind>("");
  const [text, setText] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSearch(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);
  const { items: posts, more, busy, loadMore, query } = usePaged<SharedPost>("/api/share", { kind, q: search, limit: PAGE }, (answer: { posts: SharedPost[] }) => answer.posts, (post) => post.id);
  return (
    <section className="card share-list" aria-label="공유한 전략 목록">
      <div className="share-tools">
        <input className="input" type="search" placeholder="제목이나 설명에서 찾기" aria-label="공유한 전략 찾기" value={text} onChange={(event) => setText(event.target.value)} />
        <Segmented label="전략의 종류" value={kind} onChange={setKind} options={[{ value: "", label: "모두" }, { value: "trade", label: "매매" }, { value: "chart", label: "차트" }]} />
      </div>
      <Loaded query={query} rows={5}>
        {() => (posts.length === 0 ? <Empty title={search || kind ? "찾은 글이 없어요" : "아직 공유한 전략이 없어요"}>{search || kind ? "다른 말로 찾아 보세요." : "내 전략을 첫 번째로 공유해 보세요."}</Empty> : (
          <ul>
            {posts.map((post) => (
              <li key={post.id}>
                <Link to={`/strategies/share/${post.id}`} aria-current={post.id === picked || undefined}>
                  <span className="row"><strong className="grow ellipsis">{post.title}</strong><KindBadge kind={post.kind} /></span>
                  <span className="soft share-text">{post.description}</span>
                  <small className="muted">{post.author} · {agoLabel(post.created)}{post.mine && " · 내 글"}</small>
                </Link>
              </li>
            ))}
          </ul>
        ))}
      </Loaded>
      {more && <button type="button" className="button small more" disabled={busy} onClick={loadMore}>더 보기</button>}
    </section>
  );
}

const KindBadge = ({ kind }: { kind: SharedPost["kind"] }) => <span className="badge">{kind === "trade" ? "매매 전략" : "차트 전략"}</span>;

// ------------------------------------------------------------------ 글 하나

function PostDetail({ id }: { id: number }) {
  const navigate = useNavigate();
  const query = useQuery<SharedPost>(`/api/share/${id}`, () => api.get(`/api/share/${id}`));
  const [busy, setBusy] = useState(false);
  const post = query.data;
  if (!post) return query.error ? <Problem error={query.error} onRetry={() => void query.reload()} title="글을 읽지 못했어요" /> : <Skeleton rows={8} height={24} />;
  const bring = async () => {
    setBusy(true);
    try {
      const strategy = await api.post<Strategy>(`/api/share/${id}/import`);
      adoptStrategy(strategy);
      showToast(`${quoted(strategy.name, "을", "를")} 내 전략으로 가져왔어요.`, "good");
      void navigate(`/strategies/${strategy.id}`);
    } catch (error) {
      showToast(reasonOf(error), "bad");
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!await confirmAction({ title: "이 글을 내릴까요?", yes: "내리기", danger: true, body: "다른 사람에게 더는 보이지 않아요. 이미 가져간 전략은 그 사람에게 남아요." })) return;
    try {
      await api.delete(`/api/share/${id}`);
      invalidate((key) => key.startsWith("/api/share"));
      showToast("글을 내렸어요.");
      void navigate("/strategies/share", { replace: true });
    } catch (error) {
      showToast(reasonOf(error), "bad");
    }
  };
  return (
    <article className="shared-post">
      <header>
        <div className="row"><KindBadge kind={post.kind} /><small className="muted">{post.author} · {momentLabel(post.created)}</small></div>
        <h2>{post.title}</h2>
        <p className="soft">{post.description}</p>
        <div className="row">
          <button type="button" className="button primary" disabled={busy} onClick={() => void bring()}><Icon name="plus" size={17} /> 내 전략으로 가져오기</button>
          {post.mine && <button type="button" className="button danger" onClick={() => void remove()}>글 내리기</button>}
        </div>
      </header>
      {post.kind === "trade" ? <TradeContent post={post} /> : <ChartContent post={post} />}
      <section><h3>코드</h3><CodeView source={post.source} className="boxed" /></section>
    </article>
  );
}

function TradeContent({ post }: { post: SharedPost }) {
  const { check, problem } = useCheckState(post.source);
  const { performance } = post;
  useStocks(performance?.codes ?? []);
  return (
    <>
      {problem && <p className="notice warn">조건을 카드로 보여 드리지 못했어요. {problem}</p>}
      {check?.ok && check.cards.length > 0 && <section><h3>조건</h3><ConditionCards cards={check.cards} source={post.source} /></section>}
      {performance && (
        <section>
          <h3>백테스트한 결과</h3>
          <p className="muted small-text">{shortDay(performance.from)} ~ {shortDay(performance.to)} · {performance.codes.map(nameOf).join(", ")}</p>
          <dl className="figures">
            <div><dt>수익률</dt><dd className={toneOf(performance.return_pct)}>{percent(performance.return_pct)}</dd></div>
            <div><dt>이긴 비율</dt><dd>{plainPercent(performance.win_rate_pct)}</dd></div>
            <div><dt>최대 낙폭</dt><dd>{percent(performance.mdd_pct)}</dd></div>
            <div><dt>거래 횟수</dt><dd>{number(performance.trade_count)}번</dd></div>
          </dl>
          <p className="notice">지난 시세로 계산한 과거 기록이에요. 앞으로의 수익을 뜻하지 않아요.</p>
        </section>
      )}
    </>
  );
}

const NONE: [] = [];

/** 차트 전략은 예시 차트에 그려 어떤 모양인지 보여 준다(FE-STRAT-17). */
function ChartContent({ post }: { post: SharedPost }) {
  const code = usePreviewStock();
  const stock = useStock(code);
  const { check, problem } = useCheckState(post.source);
  const layer = useMemo(() => ({ name: post.title, source: post.source, preview: true }), [post.title, post.source]);
  const wanted = check?.interval as Interval | null | undefined;
  if (problem) return <p className="notice warn">예시 차트를 그리지 못했어요. {problem}</p>;
  if (!code || !check) return null;
  return (
    <section>
      <h3>예시 차트 <small className="muted">{stock?.name ?? code}</small></h3>
      <div className="share-chart"><MarketChart code={code} interval={wanted && MINUTE_INTERVALS.includes(wanted) ? wanted : "1m"} indicators={NONE} overlays={NONE} strategy={layer} /></div>
    </section>
  );
}

// ------------------------------------------------------------------ 글 쓰기

function WriteForm({ first }: { first: number }) {
  const navigate = useNavigate();
  const { strategies, query } = useStrategies();
  const [picked, setPicked] = useState(first);
  const strategy = strategies.find((item) => item.id === picked);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [backtest, setBacktest] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const { check, problem: checkProblem } = useCheckState(strategy?.source ?? null);
  const trade = check?.ok === true && check.kind === "trade";
  const results = useQuery<{ backtests: BacktestListItem[] }>(trade ? withParams("/api/backtests", { strategy_id: picked }) : null, () => api.get("/api/backtests", { strategy_id: picked }));
  // 지금의 코드로 돌린 결과만 붙일 수 있다.
  const usable = (results.data?.backtests ?? []).filter((item) => item.status === "done" && item.request.source === strategy?.source);
  const chosen = usable.find((item) => item.id === backtest) ?? usable[0];
  useStocks(usable.flatMap((item) => item.request.codes));

  if (query.data && !strategy) return <Empty title="공유할 전략을 찾지 못했어요" action={<Link className="button small" to="/strategies/share">목록으로</Link>} />;
  if (!strategy) return <Skeleton rows={6} height={32} />;
  const problem = !check ? checkProblem ?? "코드를 검사하고 있어요." : !check.ok ? "코드에 틀린 곳이 있는 전략은 공유할 수 없어요." : trade && !chosen ? "먼저 지금의 코드로 백테스트를 돌려 주세요." : null;
  const post = async () => {
    setBusy(true);
    try {
      const made = await api.post<SharedPost>("/api/share", { title: title.trim() || strategy.name.slice(0, TITLE_LIMIT), description: description.trim(), strategy_id: strategy.id, backtest_id: trade ? chosen?.id ?? null : null });
      invalidate((key) => key.startsWith("/api/share"));
      showToast("전략을 공유했어요.", "good");
      void navigate(`/strategies/share/${made.id}`, { replace: true });
    } catch (error) {
      showToast(error instanceof ApiError && error.code === "needs_backtest" ? "지금의 코드로 돌린 백테스트가 있어야 공유할 수 있어요." : reasonOf(error), "bad");
      setBusy(false);
    }
  };
  return (
    <form className="share-form" onSubmit={(event) => { event.preventDefault(); if (!problem && !busy) void post(); }}>
      <h2>내 전략 공유하기</h2>
      <div className="field">
        <label htmlFor="share-strategy">전략</label>
        <select id="share-strategy" className="select" value={picked} onChange={(event) => { setPicked(Number(event.target.value)); setBacktest(null); }}>
          {strategies.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="share-title">제목 <span className="faint">{title.length}/{TITLE_LIMIT}</span></label>
        <input id="share-title" className="input" autoFocus maxLength={TITLE_LIMIT} value={title} placeholder={strategy.name} onChange={(event) => setTitle(event.target.value)} />
        {!title.trim() && <small className="muted">비워 두면 전략의 이름을 제목으로 써요.</small>}
      </div>
      <div className="field">
        <label htmlFor="share-text">설명 <span className="faint">{description.length}/{TEXT_LIMIT}</span></label>
        <textarea id="share-text" className="textarea" rows={5} maxLength={TEXT_LIMIT} value={description} placeholder="어떤 생각에서 만든 전략인지 적어 주세요" onChange={(event) => setDescription(event.target.value)} />
      </div>
      {trade && (
        <div className="field">
          <span className="label">함께 보여 줄 백테스트 결과</span>
          {results.data && usable.length === 0 ? (
            <p className="notice warn"><span>지금의 코드로 돌린 결과가 없어요. 매매 전략은 지난 결과와 함께 공유해요. <Link className="link" to={`/backtests?strategy=${strategy.id}`}>백테스트하러 가기</Link></span></p>
          ) : (
            <select className="select" aria-label="백테스트 결과" value={chosen?.id ?? ""} onChange={(event) => setBacktest(Number(event.target.value))}>
              {usable.map((item) => (
                <option key={item.id} value={item.id}>{shortDay(item.request.from)}~{shortDay(item.request.to)} · {item.request.codes.map(nameOf).join(", ")} · {percent(item.result?.summary.return_pct)}</option>
              ))}
            </select>
          )}
        </div>
      )}
      <p className="notice">코드 전체가 모두에게 보여요. 매매 규칙까지 그대로 공유해요.</p>
      <div className="row">
        <button type="submit" className="button primary" disabled={problem !== null || busy}>공유하기</button>
        {problem && <span className="muted">{problem}</span>}
      </div>
    </form>
  );
}
