import { particle } from "@/lib/hangul";
import type { ConditionCard } from "@/lib/types";
import { tokenizeLine, type Token } from "./words";

// 조건 카드의 식을 우리말 문장으로 푼다(FE-STRAT-09). 숫자는 카드에서 고칠 수 있게 몇 번째 값인지 함께 준다.

export type Piece = string | { value: number };

type Node =
  | { type: "number"; value: number; text: string }
  | { type: "text"; text: string }
  | { type: "name"; name: string }
  | { type: "call"; name: string; items: Node[] }
  | { type: "ago"; of: Node; bars: Node }
  | { type: "minus" | "not"; of: Node }
  | { type: "two"; sign: string; left: Node; right: Node };

const NAMES: Record<string, string> = {
  close: "종가", open: "시가", high: "고가", low: "저가", volume: "거래량", value: "거래대금",
  "last.close": "전일 종가", reference_price: "기준가격", "day.open": "오늘 시가", "day.high": "오늘 고가", "day.low": "오늘 저가",
  "day.volume": "오늘 거래량", "day.value": "오늘 거래대금",
  "bar.start": "봉 시작 시각", "bar.end": "봉 마감 시각", stock: "이 종목", "stock.code": "이 종목의 코드", "stock.exchange": "거래되는 곳",
  "stock.vi.active": "VI가 걸린 상태", "stock.vi.started": "VI가 걸림", "stock.vi.ended": "VI가 풀림",
  "market.name": "시장", "market.sidecar.started": "사이드카가 걸림", "market.sidecar.ended": "사이드카가 풀림", "market.sidecar.direction": "사이드카의 방향",
  "leader.code": "기준 종목의 코드", "leader.close": "기준 종목의 종가", "leader.last.close": "기준 종목의 전일 종가",
  "leader.suppliers": "기준 종목의 공급사", "leader.customers": "기준 종목의 고객사",
  "my.shares": "보유 수량", "my.avg_price": "평균 매수가", "my.ratio": "수익률",
  "fill.buy_qty": "산 수량", "fill.sell_qty": "판 수량", "fill.buy_price": "산 가격", "fill.sell_price": "판 가격",
  true: "늘", false: "안 함",
};

class Reader {
  private at = 0;
  private numbers = 0;
  private readonly tokens: Token[];
  constructor(text: string) {
    this.tokens = tokenizeLine(text.replace(/\s+/g, " ")).filter((token) => token.kind !== "space");
  }
  private peek(offset = 0): string {
    return this.tokens[this.at + offset]?.text ?? "";
  }
  private take(...wanted: string[]): string | null {
    const text = this.peek();
    if (!wanted.includes(text)) return null;
    this.at += 1;
    return text;
  }
  private need(text: string): void {
    if (!this.take(text)) throw new Error(`${text}이(가) 없다`);
  }
  whole(): Node {
    const node = this.or();
    if (this.at < this.tokens.length) throw new Error("다 읽지 못했다");
    return node;
  }
  private chain(next: () => Node, ...signs: string[]): Node {
    let left = next();
    for (let sign = this.sign(signs); sign; sign = this.sign(signs)) left = { type: "two", sign, left, right: next() };
    return left;
  }
  /** `>=`처럼 두 글자로 된 기호는 한 글자씩 읽혀 있어 여기서 붙인다. */
  private sign(signs: string[]): string | null {
    const two = this.peek() + this.peek(1);
    const close = this.tokens[this.at + 1]?.from === this.tokens[this.at]?.to;
    if (close && signs.includes(two)) {
      this.at += 2;
      return two;
    }
    return this.take(...signs);
  }
  private or = (): Node => this.chain(this.and, "or");
  private and = (): Node => this.chain(this.not, "and");
  private not = (): Node => (this.take("not") ? { type: "not", of: this.not() } : this.comparison());
  private comparison = (): Node => {
    const left = this.relative();
    const sign = this.sign([">=", "<=", "==", "!=", ">", "<"]);
    return sign ? { type: "two", sign, left, right: this.relative() } : left;
  };
  private relative = (): Node => this.chain(this.sum, "vs");
  private sum = (): Node => this.chain(this.product, "+", "-");
  private product = (): Node => this.chain(this.unary, "*", "/");
  private unary = (): Node => (this.take("-") ? { type: "minus", of: this.unary() } : this.atom());
  private atom(): Node {
    let node = this.base();
    while (this.take("[")) {
      node = { type: "ago", of: node, bars: this.or() };
      this.need("]");
    }
    return node;
  }
  private base(): Node {
    const token = this.tokens[this.at];
    if (!token) throw new Error("식이 끝났다");
    if (this.take("(")) {
      const inside = this.or();
      this.need(")");
      return inside;
    }
    this.at += 1;
    if (token.kind === "number") {
      const unit = this.tokens[this.at]?.kind === "unit" && this.tokens[this.at].from === token.to ? this.tokens[this.at++].text : "";
      return { type: "number", value: this.numbers++, text: token.text + unit };
    }
    if (token.kind === "string") return { type: "text", text: token.text.slice(1, -1) };
    if (!/[\p{L}_]/u.test(token.text[0])) throw new Error("모르는 글자");
    if (this.take("(")) {
      const items: Node[] = [];
      if (!this.take(")")) {
        do items.push(this.or()); while (this.take(","));
        this.need(")");
      }
      return { type: "call", name: token.text, items };
    }
    return { type: "name", name: token.text };
  }
}

class Writer {
  readonly pieces: Piece[] = [];
  private readonly values: { text: string; unit: string }[];
  constructor(values: { text: string; unit: string }[]) {
    this.values = values;
  }
  text(text: string): this {
    const last = this.pieces.length - 1;
    if (typeof this.pieces[last] === "string") this.pieces[last] += text;
    else if (text) this.pieces.push(text);
    return this;
  }
  /** 지금까지 쓴 글의 끝에 맞는 조사를 붙인다. */
  josa(withFinal: string, withoutFinal: string): this {
    const last = this.pieces.at(-1);
    const word = typeof last === "object" ? this.values[last.value].text + this.values[last.value].unit : last ?? "";
    return this.text(particle(word.replace(/[)\]"]+$/, ""), withFinal, withoutFinal));
  }
  put(node: Node): this {
    switch (node.type) {
      case "number":
        if (this.values[node.value]) this.pieces.push({ value: node.value });
        else this.text(node.text);
        return this;
      case "text":
        return this.text(`"${node.text}"`);
      case "name":
        return this.text(NAMES[node.name] ?? node.name);
      case "ago":
        return this.put(node.bars).text("봉 전 ").put(node.of);
      case "minus":
        return this.text("−").put(node.of);
      case "not":
        return this.text("(").put(node.of).text(")가 아님");
      case "two":
        return this.two(node.sign, node.left, node.right);
      case "call":
        return this.call(node.name, node.items);
    }
  }
  private two(sign: string, left: Node, right: Node): this {
    if (sign === "and") return this.put(left).text(", 그리고 ").put(right);
    if (sign === "or") return this.put(left).text(", 또는 ").put(right);
    if (sign === "vs") return this.group(right).text(" 대비 ").group(left).text(" 변화율");
    const math = { "+": " + ", "-": " − ", "*": " × ", "/": " ÷ " }[sign];
    if (math) return this.group(left).text(math).group(right);
    this.put(left).josa("이", "가").text(" ").put(right);
    switch (sign) {
      case ">": return this.text("보다 높음");
      case "<": return this.text("보다 낮음");
      case ">=": return this.text(" 이상");
      case "<=": return this.text(" 이하");
      case "==": return this.josa("과", "와").text(" 같음");
      default: return this.josa("과", "와").text(" 다름");
    }
  }
  private group(node: Node): this {
    return node.type === "two" ? this.text("(").put(node).text(")") : this.put(node);
  }
  private call(name: string, items: Node[]): this {
    const [first, second] = items;
    const over = (what: string) => this.put(first).text("의 ").put(second).text(`봉 ${what}`);
    switch (name) {
      case "sma": return over("평균");
      case "ema": return over("지수평균");
      case "stdev": return over("표준편차");
      case "highest": return over("최고");
      case "lowest": return over("최저");
      case "rsi": return first.type === "name" && first.name === "close" ? this.text("RSI ").put(second) : this.put(first).text("의 RSI ").put(second);
      case "cross_up": return this.put(first).josa("이", "가").text(" ").put(second).josa("을", "를").text(" 위로 넘는 순간");
      case "cross_down": return this.put(first).josa("이", "가").text(" ").put(second).text(" 아래로 내려가는 순간");
      case "within": return this.put(second).text(" 안에 ").put(first);
      case "has": return this.put(second).josa("이", "가").text(" ").put(first).text("임");
      case "count": return this.put(first).text("의 수");
      default:
        this.text(`${name}(`);
        items.forEach((item, index) => (index ? this.text(", ") : this).put(item));
        return this.text(")");
    }
  }
}

/** 카드의 문장. 식을 읽지 못하면 코드를 그대로 보여 주되 숫자는 고칠 수 있게 둔다. */
export function sentenceOf(card: Pick<ConditionCard, "kind" | "text" | "values">): Piece[] {
  if (card.kind === "stop_loss" && card.values.length === 1) return ["산 가격보다 ", { value: 0 }, " 내리면 가진 것을 모두 팔아요"];
  try {
    return new Writer(card.values).put(new Reader(card.text).whole()).pieces;
  } catch {
    const pieces: Piece[] = [];
    let rest = card.text;
    card.values.forEach((value, index) => {
      const at = rest.indexOf(value.text + value.unit);
      if (at < 0) return;
      if (at > 0) pieces.push(rest.slice(0, at));
      pieces.push({ value: index });
      rest = rest.slice(at + value.text.length + value.unit.length);
    });
    if (rest) pieces.push(rest);
    return pieces;
  }
}

/** 화면을 읽어 주는 프로그램과 검색에 쓸 한 줄. */
export const plainSentence = (card: ConditionCard): string =>
  sentenceOf(card).map((piece) => (typeof piece === "string" ? piece : card.values[piece.value].text + card.values[piece.value].unit)).join("");
