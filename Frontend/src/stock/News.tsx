import { useState } from "react";
import { OutLink } from "@/components/link";
import { Icon } from "@/components/Icon";
import { Problem, Segmented, Skeleton } from "@/components/ui";
import { agoLabel, momentLabel } from "@/lib/clock";
import { usePaged } from "@/lib/paged";
import type { NewsAnswer, NewsItem } from "@/lib/types";

// 뉴스와 공시. 제목과 원문 링크만 보여 준다. 본문은 받지 않는다.

type Kind = "news" | "disclosures";
const NAMES: Record<Kind, string> = { news: "뉴스", disclosures: "공시" };

function useItems(kind: Kind, code: string, limit: number) {
  return usePaged<NewsItem>(`/api/${kind}`, { code, limit }, ({ items }: NewsAnswer) => items, (item) => item.t, { every: 60_000 });
}

function Item({ item }: { item: NewsItem }) {
  const inside = <><span className="news-title">{item.title}</span><small className="muted">{item.press && `${item.press} · `}<time title={momentLabel(item.t)}>{agoLabel(item.t)}</time></small></>;
  return <li>{item.link ? <OutLink href={item.link}>{inside}<Icon name="external" size={14} /></OutLink> : <div>{inside}</div>}</li>;
}

export function NewsList({ kind, code, limit = 20, all }: { kind: Kind; code: string; limit?: number; all?: boolean }) {
  const { items, more, known, busy, loadMore, query } = useItems(kind, code, limit);
  if (!query.data) return query.error ? <Problem error={query.error} onRetry={() => void query.reload()} /> : <Skeleton rows={4} height={34} />;
  if (!known) return <div className="empty"><strong>{NAMES[kind]}를 받는 곳이 아직 없어요</strong><span>시세 서버가 {NAMES[kind]}를 주면 여기에 나와요.</span></div>;
  if (items.length === 0) return <div className="empty"><strong>{NAMES[kind]}가 없어요</strong><span>모아 둔 {NAMES[kind]} 가운데 이 종목의 것이 없어요.</span></div>;
  return (
    <>
      <ul className="news-list">{items.map((item) => <Item key={`${item.t}:${item.title}`} item={item} />)}</ul>
      {all && more && <button type="button" className="button wide" disabled={busy} onClick={loadMore}>{busy ? "불러오는 중" : "더 보기"}</button>}
    </>
  );
}

export function NewsPanel({ code, onAll }: { code: string; onAll: () => void }) {
  const [kind, setKind] = useState<Kind>("news");
  return (
    <div className="stat-panel">
      <div className="panel-head">
        <h2>뉴스·공시</h2><span className="grow" />
        <Segmented label="뉴스와 공시" value={kind} onChange={setKind} options={[{ value: "news", label: "뉴스" }, { value: "disclosures", label: "공시" }]} />
        <button type="button" className="text-button" onClick={onAll}>모두 보기</button>
      </div>
      <div className="panel-scroll"><NewsList kind={kind} code={code} limit={10} /></div>
    </div>
  );
}
