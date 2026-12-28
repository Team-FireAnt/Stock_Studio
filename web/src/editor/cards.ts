import type { Card, CardSection, Chip, CompileOut, Diagnostic } from '../api/types';
import { bare, toText } from './chips';
import { diff, moveRange, type Range } from './edits';
import type { Compiled } from './useCompile';

/** 카드를 보여 주는 순서와 제목 */
export const SECTIONS: readonly { id: CardSection; title: string }[] = [
  { id: 'stocks', title: '볼 종목' },
  { id: 'when', title: '사는 조건' },
  { id: 'buy', title: '사는 방법' },
  { id: 'sell', title: '파는 조건' },
  { id: 'guard', title: '안전장치' },
  { id: 'chart', title: '차트 표시' },
  { id: 'signal', title: '신호' },
];

/** 값 하나가 지금 코드의 어디에 무엇으로 적혀 있는지 */
export interface ChipNow {
  chip: Chip;
  text: string;
  /** 그 자리의 글자를 읽을 수 없으면 null. 고치는 도중에 잠깐 생긴다 */
  at: Range | null;
}
export interface CardNow {
  /** 값을 고치거나 다른 카드를 지워도 바뀌지 않는 이름. 카드의 id 는 순서대로 붙은 것일 수 있어 쓰지 않는다 */
  key: string;
  card: Card;
  parts: (string | ChipNow)[];
  /** 지금 코드에서 차지하는 줄. 1부터 센다 */
  from: number;
  to: number;
  problems: Diagnostic[];
}

export interface CardsNow {
  cards: CardNow[];
  /** 문법 오류와, 어느 카드에도 들지 않는 문제. 오류가 있으면 카드로 옮기지 못한 문장이 있을 수 있다 */
  rest: Diagnostic[];
}

/**
 * 컴파일 결과의 카드를 지금 코드에 맞춘다. 결과는 조금 늦게 오지만 카드는 코드와 다른 값을 보여 주면 안 되므로,
 * 그 사이에 바뀐 만큼 자리를 옮겨 지금 코드의 글자를 읽는다. 지워진 카드는 바로 뺀다.
 *
 * 카드의 지우기로 바뀐 것이면 지운 카드를 removed 로 준다(지운 카드가 맨 뒤). 코드만 견주어서는 알 수 없을 때가 있다.
 * 비슷한 두 조건 가운데 하나를 지웠을 때가 그렇고, 이름을 붙인 조건은 이름을 쓴 자리만 지워서 조건의 글자가 그대로 남는다.
 */
export function cardsNow(
  result: CompileOut & Partial<Compiled>, source: string, removed: readonly Card[] = [],
): CardsNow {
  const compiled = result.source ?? source;
  const edits = removed.at(-1)?.remove ?? diff(compiled, source);
  const alive = result.cards.filter((card) => !removed.includes(card) && !edits.some((e) => covers(e, card.span)));
  const owned = new Map<Card, Diagnostic[]>();
  const rest: Diagnostic[] = [];
  for (const d of result.diagnostics) {
    const owner = d.check === 'syntax' ? undefined : ownerOf(alive, d);
    if (owner) owned.set(owner, [...(owned.get(owner) ?? []), d]);
    else rest.push(d);
  }
  const count = new Map<string, number>();
  const cards = alive.map((card) => {
    const at = moveRange(card.span, edits) ?? card.span;
    const shape = shapeOf(card, compiled);
    count.set(shape, (count.get(shape) ?? 0) + 1);
    return {
      key: `${shape} ${count.get(shape)}`,
      card,
      parts: card.parts.map((p) => (typeof p === 'string' ? p : chipNow(p, source, moveRange(p.span, edits)))),
      from: lineAt(source, at.start),
      to: lineAt(source, at.end),
      problems: owned.get(card) ?? [],
    };
  });
  return { cards, rest };
}

/** outer 가 inner 를 통째로 덮는지. 길이가 없는 자리, 곧 끼워 넣기만 하는 편집은 아무것도 덮지 않는다 */
const covers = (outer: Range, inner: Range) =>
  outer.start < outer.end && outer.start <= inner.start && inner.end <= outer.end;

/** 카드와, 그 안에 든 조건들. 안에 든 조건은 그것을 쓰는 카드 바로 앞에 한 칸 들여 적혀 있고 혼자 남지 않는다 */
export function withInner(peers: readonly CardNow[], item: CardNow): CardNow[] {
  const at = peers.indexOf(item);
  let from = at;
  while (from > 0 && peers[from - 1]!.card.depth > item.card.depth) from--;
  return peers.slice(from, at + 1);
}

/** 카드의 코드에서 값을 뺀 글자. "sell take_profit(target, _)" */
function shapeOf({ section, span, parts }: Card, code: string): string {
  // 이름을 붙인 상수는 다른 줄에 적혀 있다
  const values = parts.flatMap((p) => (typeof p !== 'string' && covers(span, p.span) ? [p.span] : []));
  values.sort((a, b) => a.start - b.start);
  let shape = `${section} `;
  let at = span.start;
  for (const { start, end } of values) {
    shape += `${code.slice(at, start)}_`;
    at = end;
  }
  return shape + code.slice(at, span.end);
}

function chipNow(chip: Chip, source: string, at: Range | null): ChipNow {
  const now = at && source.slice(at.start, at.end);
  // 그대로면 컴파일러가 준 글자를 쓴다. 종목코드로 적은 종목의 이름은 컴파일러만 안다
  const text = now === chip.source ? chip.text : now === null ? null : toText(chip.kind, now);
  return text === null ? { chip, text: chip.text, at: null } : { chip, text, at };
}

/**
 * 문제가 들어 있는 가장 작은 카드. 여러 종목을 사는 전략에서는 "한미반도체를 사는 조건"과 "한미반도체 10주 매수"가
 * 같은 코드를 가리킨다. 그럴 때는 고칠 값이 있는 카드에 붙인다.
 */
function ownerOf(cards: readonly Card[], { span }: Diagnostic): Card | undefined {
  const size = (c: Card) => c.span.end - c.span.start;
  const values = (c: Card) => c.parts.filter((p) => typeof p !== 'string').length;
  return cards.filter((c) => covers(c.span, span)).sort((a, b) => size(a) - size(b) || values(b) - values(a))[0];
}

const lineAt = (text: string, at: number) => text.slice(0, at).split('\n').length;

/** 카드의 문장 */
export const sentence = (parts: readonly (string | { text: string })[]) =>
  parts.map((p) => (typeof p === 'string' ? p : p.text)).join('');

/** 어느 묶음에서 무슨 말을 하는 카드인지. 같은 문장이 사는 조건에도 파는 조건에도 있을 수 있다 */
export const cardText = ({ section }: Card, parts: Parameters<typeof sentence>[0]) => `${section} ${sentence(parts)}`;

/** 새로 생기거나 문장이 달라진 카드들의 cardText. 한 줄에 카드가 여럿일 때 바뀐 줄로는 어느 카드인지 알 수 없다 */
export function newCards(before: CompileOut, after: CompileOut): string[] {
  const texts = ({ cards }: CompileOut) => cards.map((c) => cardText(c, c.parts));
  const known = new Set(texts(before));
  return texts(after).filter((text) => !known.has(text));
}

export interface Phrase {
  before: string;
  value: ChipNow;
  after: string;
}

/** 띄어 쓰지 않은 글자를 값과 묶는다. 줄이 바뀔 때 "3배를" 이 "3" 과 "배를" 로 갈라지지 않게 한다 */
export function phrases(parts: CardNow['parts']): (string | Phrase)[] {
  const out: (string | Phrase)[] = [];
  let left = ''; // 아직 내보내지 않은 글자
  parts.forEach((part) => {
    if (typeof part === 'string') {
      const phrase = out.at(-1);
      if (left || phrase === undefined || typeof phrase === 'string') left += part;
      else {
        phrase.after = /^\S*/.exec(part)![0];
        left = part.slice(phrase.after.length);
      }
    } else {
      const before = /\S*$/.exec(left)![0];
      out.push(left.slice(0, left.length - before.length), { before, value: part, after: '' });
      left = '';
    }
  });
  return [...out, left].filter((p) => p !== '');
}

// ---- 말로 더하기 ----

/** 코드에 has 가 없을 때 권하는 말. 앞의 것부터 보여 준다 */
type Ideas = readonly { has: RegExp; text: string }[];
/** 사고파는 전략에도 차트만 그리는 코드에도 더할 수 있는 것 */
const SHOWN: Ideas = [
  { has: /\balert\s*\(/, text: '20봉 최고가를 넘으면 알려 줘' },
  { has: /\bmark\s*\(/, text: '20봉 최저가를 깨면 차트에 표시해 줘' },
];
const BUYS = /\bbuy\s*\(/;
const INDEX = /\bkos(pi|daq)\b/;
const IDEAS: Ideas = [
  { has: /\bstop_loss\s*\(/, text: '1.5% 떨어지면 팔아 줘' },
  { has: /\btake_profit\s*\(/, text: '3% 오르면 팔아 줘' },
  { has: INDEX, text: '코스피가 전날보다 올랐을 때만 사 줘' },
  { has: /\bdaily_loss_limit\b/, text: '오늘 손실이 3만 원을 넘으면 그만 사 줘' },
  { has: /\bbetween_time\s*\(/, text: '오후 2시 반 이후에는 사지 마' },
  { has: /\bmax_hold\s*\(/, text: '산 지 1시간이 지나면 팔아 줘' },
  { has: /\bhighlight\s*\(/, text: '20봉 평균보다 높은 구간을 노란색으로 칠해 줘' },
  { has: /\bvolume\b/, text: '거래량이 평소의 3배를 넘을 때만 사 줘' },
  ...SHOWN,
];
const CHART_IDEAS: Ideas = [
  { has: /\bplot\s*\(/, text: '20봉 평균선을 주황색으로 그려 줘' },
  { has: /\bhighlight\s*\(/, text: '거래량이 평소의 3배를 넘은 구간을 노란색으로 칠해 줘' },
  ...SHOWN,
  { has: BUYS, text: '20봉 최고가를 넘으면 10주 사 줘' },
];
const FIRST = ['SK하이닉스가 1% 넘게 오르면 한미반도체를 10주 사 줘', ...CHART_IDEAS.slice(0, 2).map((i) => i.text)];

/** 새로 만든 전략처럼 이름과 빈 틀만 있는지. 아직 쓰지 않은 코드는 틀린 코드가 아니다 */
export const isBlank = (source: string) => !bare(source).replace(/\bstrategy\b|\bon\s+\w+\s*\([^)]*\)|[{}\s]/g, '');

/** 이 코드에 아직 없는 것 가운데 말로 더해 볼 만한 문장. 셋까지이고, 다 갖춘 코드에는 없다. 지수를 모르는 시세면 지수 조건은 권하지 않는다 */
export function suggestions(source: string, hasIndex = true): string[] {
  if (isBlank(source)) return FIRST;
  const code = bare(source);
  const ideas = BUYS.test(code) ? IDEAS : CHART_IDEAS;
  return ideas.filter((i) => !i.has.test(code) && (hasIndex || i.has !== INDEX)).map((i) => i.text).slice(0, 3);
}
