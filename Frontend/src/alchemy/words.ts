// Alchemy의 낱말 사전. 자동완성, 낱말 설명, 색칠이 함께 쓴다(FE-STRAT-05).
// 언어의 정의는 Alchemy 명세 3장이다. 낱말이 늘면 여기에 한 줄을 더한다.

export type WordKind = "keyword" | "field" | "function" | "output";
export interface Word {
  name: string;
  kind: WordKind;
  /** 값의 종류나 쓰는 모양. */
  form: string;
  help: string;
  /** 자동완성이 넣을 글. `#{…}`는 이어서 고칠 자리다. */
  snippet?: string;
  /** 어느 전략에서만 쓰는지. */
  only?: "chart" | "trade";
}

const field = (name: string, form: string, help: string, only?: Word["only"]): Word => ({ name, kind: "field", form, help, only });
const func = (name: string, form: string, help: string, snippet: string): Word => ({ name, kind: "function", form, help, snippet });
const output = (name: string, form: string, help: string, snippet: string, only?: Word["only"]): Word => ({ name, kind: "output", form, help, snippet, only });
const keyword = (name: string, form: string, help: string, snippet?: string): Word => ({ name, kind: "keyword", form, help, snippet });

export const WORDS: Word[] = [
  keyword("on", "on candle(1m) { … }", "봉이 끝날 때마다 안의 문장을 차례로 계산해요.", "on candle(#{1m}) {\n    #{}\n}"),
  keyword("stop_loss", "stop_loss = 3%", "매수하려면 on 앞에 0% 초과 30% 이하의 손절률을 적어요.", "stop_loss = #{3%}"),
  keyword("max_buys", "max_buys = 3", "처음 사는 주문을 포함해 몇 번까지 살지 1부터 10까지 적어요. 생략하면 한 번만 사요.", "max_buys = #{3}"),
  keyword("leader", "leader = \"종목\"", "기준 종목을 정해요. on 앞에 한 줄로 적어요. 회사 이름으로 적으면 종목 코드로 바꿔 저장해요.", "leader = \"#{}\""),
  keyword("all", "sell(all)", "가진 주식을 모두 팔아요."),
  keyword("half", "sell(half)", "가진 주식의 절반을 팔아요."),
  keyword("if", "if 조건 { buy(10주) }", "조건이 맞는 봉에서만 안의 주문을 내요.", "if #{close > open} {\n        #{}\n    }"),
  keyword("signal", "signal 이름 = 조건", "조건이 맞은 봉에 이름을 남겨요. 다른 식에서 쓸 수는 없어요.", "signal #{up} = #{close > open}"),
  keyword("and", "조건 and 조건", "둘 다 맞아야 맞아요."),
  keyword("or", "조건 or 조건", "하나만 맞아도 맞아요."),
  keyword("not", "not 조건", "조건을 뒤집어요."),
  keyword("true", "참", "늘 맞는 조건이에요."),
  keyword("false", "거짓", "늘 틀린 조건이에요."),

  field("close", "가격", "이번 봉의 종가예요. close[1]은 바로 앞 봉의 종가예요."),
  field("open", "가격", "이번 봉의 시가예요."),
  field("high", "가격", "이번 봉의 고가예요."),
  field("low", "가격", "이번 봉의 저가예요."),
  field("volume", "수량", "이번 봉의 거래량이에요."),
  field("value", "금액", "이번 봉의 거래대금이에요."),
  field("last.close", "가격", "전 거래일의 종가예요."),
  field("reference_price", "가격", "따로 받은 기준가격이에요. 주는 곳이 없으면 모름이에요."),
  field("day.open", "가격", "오늘의 시가예요."),
  field("day.high", "가격", "오늘 이 봉까지의 고가예요."),
  field("day.low", "가격", "오늘 이 봉까지의 저가예요."),
  field("day.volume", "수량", "오늘 이 봉까지 쌓인 거래량이에요."),
  field("day.value", "금액", "오늘 이 봉까지 쌓인 거래대금이에요."),
  keyword("vs", "close vs last.close", "오른쪽 값에 비해 왼쪽 값이 얼마나 바뀌었는지 비율로 구해요."),
  field("bar.start", "시각", "봉이 시작한 시각이에요."),
  field("bar.end", "시각", "봉이 끝난 시각이에요."),
  field("stock", "종목", "지금 계산하는 종목이에요."),
  field("stock.code", "글자", "지금 계산하는 종목의 코드예요."),
  field("stock.exchange", "글자", "종목이 거래되는 곳이에요."),
  field("stock.vi.active", "조건", "VI가 걸려 있는지예요."),
  field("stock.vi.started", "사건", "VI가 걸린 일이에요. within(stock.vi.started, 5m)처럼 써요."),
  field("stock.vi.ended", "사건", "VI가 풀린 일이에요."),
  field("market.name", "글자", "종목이 든 시장의 이름이에요."),
  field("market.sidecar.started", "사건", "사이드카가 걸린 일이에요."),
  field("market.sidecar.ended", "사건", "사이드카가 풀린 일이에요."),
  field("market.sidecar.direction", "글자", "사이드카의 방향이에요."),
  field("leader.code", "글자", "기준 종목의 코드예요."),
  field("leader.close", "가격", "기준 종목의 종가예요."),
  field("leader.last.close", "가격", "기준 종목의 전 거래일 종가예요. leader.close vs leader.last.close로 등락률을 구해요."),
  field("leader.suppliers", "종목 묶음", "기준 종목에 납품하는 회사들이에요. 공시에서 그때까지 알려진 관계만 봐요."),
  field("leader.customers", "종목 묶음", "기준 종목이 납품하는 회사들이에요. 공시에서 그때까지 알려진 관계만 봐요."),
  field("my.shares", "수량", "가진 수량이에요. 없으면 0주예요.", "trade"),
  field("my.avg_price", "가격", "평균 매수가예요. 가진 것이 없으면 모름이에요.", "trade"),
  field("my.ratio", "비율", "비용을 빼기 전의 수익률이에요. 가진 것이 없으면 모름이에요.", "trade"),
  field("fill.buy_qty", "수량", "켜 둔 매매 전략이 이번 봉에 산 수량이에요. 차트 전략에서만 써요.", "chart"),
  field("fill.sell_qty", "수량", "켜 둔 매매 전략이 이번 봉에 판 수량이에요. 차트 전략에서만 써요.", "chart"),
  field("fill.buy_price", "가격", "켜 둔 매매 전략이 이번 봉에 산 가격이에요. 차트 전략에서만 써요.", "chart"),
  field("fill.sell_price", "가격", "켜 둔 매매 전략이 이번 봉에 판 가격이에요. 차트 전략에서만 써요.", "chart"),

  func("sma", "sma(값, 봉 수)", "이번 봉까지의 평균이에요. 앞의 3봉만 보려면 sma(close[1], 3)이에요.", "sma(#{close}, #{20})"),
  func("ema", "ema(가격, 봉 수)", "가까운 봉을 더 무겁게 보는 평균이에요.", "ema(#{close}, #{12})"),
  func("rsi", "rsi(가격, 봉 수)", "오른 폭과 내린 폭을 견준 0~100의 값이에요.", "rsi(#{close}, #{14})"),
  func("stdev", "stdev(값, 봉 수)", "값이 평균에서 얼마나 흩어져 있는지예요. 볼린저밴드의 윗선은 sma(close, 20) + 2 * stdev(close, 20)이에요.", "stdev(#{close}, #{20})"),
  func("highest", "highest(값, 봉 수)", "이번 봉까지 가장 높은 값이에요. 앞의 20봉만 보려면 highest(high[1], 20)이에요.", "highest(#{high[1]}, #{20})"),
  func("lowest", "lowest(값, 봉 수)", "이번 봉까지 가장 낮은 값이에요.", "lowest(#{low[1]}, #{20})"),
  func("cross_up", "cross_up(값, 값)", "앞의 값이 뒤의 값을 위로 넘은 봉에서만 맞아요.", "cross_up(#{sma(close, 5)}, #{sma(close, 20)})"),
  func("cross_down", "cross_down(값, 값)", "앞의 값이 뒤의 값 아래로 내려간 봉에서만 맞아요.", "cross_down(#{sma(close, 5)}, #{sma(close, 20)})"),
  func("within", "within(사건, 5m)", "그 사건이 정한 시간 안에 있었는지예요.", "within(#{stock.vi.started}, #{5m})"),
  func("has", "has(종목 묶음, stock)", "지금 종목이 묶음에 들어 있는지예요.", "has(#{leader.suppliers}, stock)"),
  func("count", "count(종목 묶음)", "묶음에 든 종목의 수예요.", "count(#{leader.suppliers})"),

  output("draw", "draw(값, \"색\")", "값을 차트에 선으로 그려요.", "draw(#{close}, \"#{blue}\")"),
  output("mark", "mark(조건, \"글자\", \"색\", \"모양\", 가격)", "조건이 맞은 봉에 표시를 찍어요. 색, 모양, 가격은 빼도 돼요.", "mark(#{close > open}, \"#{Up}\", \"#{yellow}\", \"#{circle}\")"),
  output("line", "line(값, \"색\")", "정해진 값에 가로선을 그어요.", "line(#{80000원}, \"#{gray}\")"),
  output("panel", "panel(\"제목\") { … }", "차트 아래에 칸을 따로 만들어 그려요.", "panel(\"#{RSI}\") {\n        #{}\n    }"),
  output("buy", "buy(10주) · buy(10주, close, 5m)", "주문을 내요. 가격을 적으면 지정가, 시간까지 적으면 그동안만 기다려요. 추가 매수는 max_buys로 정해요.", "buy(#{10주})", "trade"),
  output("sell", "sell(all) · sell(half)", "가진 주식을 팔아요. 가진 것보다 많이 팔지 않아요.", "sell(#{all})", "trade"),
];

export const WORD_BY_NAME = new Map(WORDS.map((word) => [word.name, word]));
export const COLORS = ["red", "orange", "yellow", "green", "blue", "purple", "gray", "black"];
export const SHAPES = ["circle", "star", "up", "down"];

// ---------------------------------------------------------------- 색칠

export type TokenKind = "comment" | "string" | "number" | "unit" | WordKind | "definition" | "name" | "sign" | "space";
export interface Token { kind: TokenKind; text: string; from: number; to: number }

const KEYWORDS = new Set([...WORDS.filter((word) => word.kind === "keyword").map((word) => word.name), "chart", "trade"]);
const FUNCTIONS = new Set([...WORDS.filter((word) => word.kind === "function").map((word) => word.name), "candle", "bar_close"]);
const OUTPUTS = new Set(WORDS.filter((word) => word.kind === "output").map((word) => word.name));
const FIELDS = new Set(WORDS.filter((word) => word.kind === "field").map((word) => word.name));
const FIELD_ROOTS = new Set(["leader", "my", "day", "bar", "last", "stock", "market", "fill"]);
const UNIT = /(?:%|KRW|shares|m(?![\p{L}\p{N}_])|(?:천만|천|만|억)?(?:원|주)|천만|천|만|억)/uy;
const NUMBER = /\d+(?:\.\d+)?/y;
const NAME = /[\p{L}_][\p{L}\p{N}\p{M}_]*/uy;

const match = (pattern: RegExp, text: string, at: number): number => {
  pattern.lastIndex = at;
  return pattern.exec(text)?.[0].length ?? 0;
};

/** 한 줄의 `at` 자리에서 시작하는 낱말 하나. 편집기와 읽기만 하는 코드가 같은 규칙으로 칠한다. */
export function readToken(line: string, at: number): { kind: TokenKind; end: number } {
  const letter = line[at];
  if (/\s/.test(letter)) {
    let end = at + 1;
    while (end < line.length && /\s/.test(line[end])) end += 1;
    return { kind: "space", end };
  }
  if (line.startsWith("//", at)) return { kind: "comment", end: line.length };
  if (letter === '"') {
    let end = at + 1;
    while (end < line.length && line[end] !== '"') end += line[end] === "\\" ? 2 : 1;
    return { kind: "string", end: Math.min(line.length, end + 1) };
  }
  if (at > 0 && /\d/.test(line[at - 1])) {
    const unit = match(UNIT, line, at);
    if (unit) return { kind: "unit", end: at + unit };
  }
  const digits = match(NUMBER, line, at);
  if (digits) return { kind: "number", end: at + digits };
  let length = match(NAME, line, at);
  if (length) {
    // 점으로 이어진 이름은 한 낱말로 본다.
    const root = line.slice(at, at + length);
    if (FIELD_ROOTS.has(root)) {
      while (line[at + length] === ".") {
        const next = match(NAME, line, at + length + 1);
        if (!next) break;
        length += next + 1;
      }
    }
    const word = line.slice(at, at + length);
    const end = at + length;
    if (root === "leader" && word !== root) return { kind: "field", end };
    if (KEYWORDS.has(word)) return { kind: "keyword", end };
    if (OUTPUTS.has(word)) return { kind: "output", end };
    if (FUNCTIONS.has(word)) return { kind: "function", end };
    if (FIELDS.has(word) || FIELD_ROOTS.has(root)) return { kind: "field", end };
    // 이름을 정하는 자리. `이름 = 식`과 `signal 이름 = 식`.
    if (/^\s*=(?!=)/.test(line.slice(end)) && /^\s*(?:signal\s+)?$/.test(line.slice(0, at))) return { kind: "definition", end };
    return { kind: "name", end };
  }
  return { kind: "sign", end: at + 1 };
}

export function tokenizeLine(line: string): Token[] {
  const tokens: Token[] = [];
  for (let at = 0; at < line.length;) {
    const { kind, end } = readToken(line, at);
    tokens.push({ kind, text: line.slice(at, end), from: at, to: end });
    at = end;
  }
  return tokens;
}

/** 글자 자리에 있는 낱말. 점으로 이어진 이름은 통째로 준다. */
export function wordAt(line: string, column: number): Token | null {
  return tokenizeLine(line).find((token) => token.from <= column && column < token.to && !["space", "sign", "comment"].includes(token.kind)) ?? null;
}

/** `leader = "…"` 줄의 따옴표 안쪽. 이름을 보여 주고 고르는 데 쓴다(FE-STRAT-20). */
export const LEADER_LINE = /^([ \t]*leader[ \t]*=[ \t]*")((?:[^"\\\n]|\\.)*)("?)/m;
export const STOCK_CODE = /^[0-9A-Z]{6}$/;

export interface LeaderText { from: number; to: number; text: string }
export function leaderOf(source: string): LeaderText | null {
  const found = LEADER_LINE.exec(source);
  if (!found) return null;
  const from = found.index + found[1].length;
  return { from, to: from + found[2].length, text: found[2] };
}

/** 검사 결과의 줄과 칸(1부터)을 글자 자리로 바꾼다. 칸은 글자 하나를 하나로 센다. */
export function offsetOf(source: string, line: number, column: number): number {
  let start = 0;
  for (let count = 1; count < line; count += 1) {
    const next = source.indexOf("\n", start);
    if (next < 0) return source.length;
    start = next + 1;
  }
  const end = source.indexOf("\n", start);
  const letters = [...source.slice(start, end < 0 ? source.length : end)];
  return start + letters.slice(0, Math.max(0, column - 1)).join("").length;
}

export const EMPTY_STRATEGY = "on candle(1m) {\n    \n}\n";
