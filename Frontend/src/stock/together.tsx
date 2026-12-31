import { api } from "@/lib/api";
import { dayOf, shortDay } from "@/lib/clock";
import { josa } from "@/lib/hangul";
import { useQuery } from "@/lib/query";
import type { NewsAnswer, NewsItem } from "@/lib/types";

// 어느 날과 함께 있던 뉴스와 공시. 홈, 종목 분석, 디버거가 함께 쓴다.
// 찾아봤는데 없는 것과, 받는 곳이 없거나 읽지 못해서 모르는 것을 가른다(FE-RULE-03).

export type EventKind = "news" | "disclosures";
export const EVENT_KINDS: EventKind[] = ["news", "disclosures"];
export const EVENT_LABEL: Record<EventKind, string> = { news: "뉴스", disclosures: "공시" };

/** 한 종목의 한 종류를 읽은 것. `items`가 null이면 받는 곳이 없다. */
export interface EventPart { kind: EventKind; code: string; items: NewsItem[] | null; more: boolean; knownFrom: number | null; failed: boolean }
export interface TogetherItem extends NewsItem { kind: EventKind; code: string }

const PAGE = 100;
const keyOf = ({ t, title, link }: NewsItem) => `${t} ${title} ${link}`;

/** 기간에 나온 것을 늦은 것부터 `most`개까지 읽는다. 한 번에 다 오지 않으면 이어서 읽는다. */
export async function readEvents(kind: EventKind, code: string, period: { from: number; to?: number }, most: number): Promise<EventPart> {
  const items: NewsItem[] = [];
  const seen = new Set<string>();
  let before: number | undefined;
  for (;;) {
    const answer = await api.get<NewsAnswer>(`/api/${kind}`, { code, ...period, before, limit: Math.min(PAGE, most) });
    if (answer.items === null) return { kind, code, items: null, more: false, knownFrom: null, failed: false };
    const fresh = answer.items.filter((item) => !seen.has(keyOf(item)));
    for (const item of fresh) seen.add(keyOf(item));
    items.push(...fresh);
    const last = answer.items.at(-1);
    const more = answer.more && last !== undefined;
    if (!more || items.length >= most) return { kind, code, items: items.slice(0, most), more: more || items.length > most, knownFrom: answer.known_from, failed: false };
    // 같은 때에 나온 것이 쪽의 끝에서 갈리지 않게, 마지막 것의 때를 넣어 다시 묻고 겹친 것을 뺀다. 모두 겹쳤으면 그 앞으로 넘어간다.
    before = fresh.length > 0 ? last.t + 1 : last.t;
  }
}

const failedPart = (kind: EventKind, code: string): EventPart => ({ kind, code, items: [], more: false, knownFrom: null, failed: true });

/** 하나를 읽지 못해도 나머지는 보여 준다. */
export const readAllEvents = (codes: string[], period: { from: number; to?: number }, most: number): Promise<EventPart[]> =>
  Promise.all(codes.flatMap((code) => EVENT_KINDS.map((kind) => readEvents(kind, code, period, most).catch(() => failedPart(kind, code)))));

/** 그날 0시부터 지금까지 나온 것. 1분마다 다시 읽는다. */
export function useEventsSince(code: string, from: number | null, most: number) {
  return useQuery<EventPart[]>(from === null ? null : `together|${code}|${from}|${most}`, () => readAllEvents([code], { from: from! }, most), { fresh: 30_000, every: 60_000 });
}

export const joinEvents = (parts: EventPart[]): TogetherItem[] =>
  parts.flatMap(({ kind, code, items }) => (items ?? []).map((item) => ({ ...item, kind, code }))).sort((a, b) => b.t - a.t);

const both = (kinds: EventKind[]) => kinds.map((kind) => EVENT_LABEL[kind]).join("와 ");
const kindsWhere = (parts: EventPart[], look: (part: EventPart) => boolean) => EVENT_KINDS.filter((kind) => parts.some((part) => part.kind === kind && look(part)));

/** 목록이 빈 까닭과, 목록에 빠져 있을 수 있는 것. `when`은 "오늘"처럼 앞에 붙이는 말이다. */
export function eventNotes(parts: EventPart[], shown: number, when: string, from: number): string[] {
  const missing = kindsWhere(parts, (part) => part.items === null);
  const failed = kindsWhere(parts, (part) => part.failed);
  const known = EVENT_KINDS.filter((kind) => !missing.includes(kind) && !failed.includes(kind));
  const notes: string[] = [];
  if (shown === 0 && known.length > 0) notes.push(known.length === 2 ? `${when} 나온 뉴스나 공시가 없어요.` : `${when} 나온 ${josa(EVENT_LABEL[known[0]], "은", "는")} 없어요.`);
  if (missing.length > 0) notes.push(`${josa(both(missing), "은", "는")} 받는 곳이 아직 없어서 알 수 없어요.`);
  if (failed.length > 0) notes.push(`${josa(both(failed), "을", "를")} 읽지 못했어요.`);
  for (const kind of known) {
    const start = Math.max(0, ...parts.filter((part) => part.kind === kind).map((part) => part.knownFrom ?? 0));
    if (start > from) notes.push(`${josa(EVENT_LABEL[kind], "은", "는")} ${shortDay(dayOf(start))}부터 모은 것만 있어요.`);
  }
  return notes;
}

export function EventNotes({ notes }: { notes: string[] }) {
  return <>{notes.map((note) => <p key={note} className="muted small-text">{note}</p>)}</>;
}
