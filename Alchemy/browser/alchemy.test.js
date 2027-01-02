// 브라우저 VM의 시험이다. ../build.sh로 만든 뒤 `node --test browser/alchemy.test.js`로 돌린다. 종목 코드와 가격은 모두 지어낸 것이다.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { loadAlchemy } from "./alchemy.js";

const here = import.meta.dirname;
const wasm = readFileSync(path.join(here, "alchemy.wasm"));
const nativeVm = path.join(here, "../target/release/alchemy-vm");
const scratch = mkdtempSync(path.join(tmpdir(), "alchemy-test-"));
after(() => rmSync(scratch, { recursive: true }));

// VM이 쓰는 메모리의 크기를 보려고 띄우는 자리를 엿본다.
let memory;
const instantiate = WebAssembly.instantiate;
WebAssembly.instantiate = async (...inputs) => {
  const instance = await instantiate(...inputs);
  memory = instance.exports.memory;
  return instance;
};
const vm = await loadAlchemy(wasm);
WebAssembly.instantiate = instantiate;

const CODE = "990010";
const LEADER = "990020";
const COLUMNS = ["t", "open", "high", "low", "close", "volume", "value", "session", "prev_close"];
const OPENING = Date.parse("2026-12-28T09:00:00+09:00") / 1000;
const DAY = 86_400;

/** 종가만 정한 1분봉. */
function barsOf(closes, { code = CODE, interval = "1m", from = OPENING, step = 60, prevClose = 100 } = {}) {
  const rows = closes.map((close, index) => {
    const open = closes[index - 1] ?? close;
    const high = open === null || close === null ? null : Math.max(open, close);
    const low = open === null || close === null ? null : Math.min(open, close);
    return [from + step * (index + 1), open, high, low, close, 10, close === null ? null : close * 10, "regular", prevClose];
  });
  return { code, interval, columns: COLUMNS, rows };
}

/** 씨앗이 같으면 늘 같은 봉. */
function madeUpBars(count, seed, options) {
  let state = seed;
  const random = () => {
    state = (Math.imul(state, 1_103_515_245) + 12_345) >>> 0;
    return state / 2 ** 32;
  };
  const closes = [];
  for (let price = 50_000, index = 0; index < count; index += 1) {
    price = Math.max(1_000, price + Math.round((random() - 0.5) * 8) * 50);
    closes.push(price);
  }
  const bars = barsOf(closes, options);
  for (const row of bars.rows) {
    row[2] += Math.round(random() * 3) * 50;
    row[3] -= Math.round(random() * 3) * 50;
    row[5] = 1 + Math.floor(random() * 5_000);
    row[6] = row[5] * row[4];
  }
  return bars;
}

const slice = (bars, from, to) => ({ ...bars, rows: bars.rows.slice(from, to) });
const evaluate = (source, bars, more) => vm.evaluate({ source, code: CODE, bars: Array.isArray(bars) ? bars : [bars], ...more });
const valuesOf = (result, index = 0) => [...result.plots[index].values];
/** 값은 비교하기 쉽게 보통 배열로 바꾼다. NaN끼리는 같다고 본다. */
const plain = (result) => ({ ...result, plots: result.plots.map((plot) => ({ ...plot, values: [...plot.values] })) });
const onlyError = (result) => {
  assert.equal(result.ok, false);
  assert.equal(result.errors.length, 1);
  return result.errors[0];
};
const chart = (body) => `on candle(1m) {\n${body}\n}`;

// ---------------------------------------------------------------- 검사

test("검사 결과의 칸은 명세 4.10과 같다", () => {
  assert.deepEqual(vm.check("chart\non candle(5m) { draw(close) }"), {
    ok: true, interval: "5m", errors: [], kind: "chart", required_fields: ["bar_close_time", "close"],
    requirements: { leader: false, relations: false, ticks: false, fills: false }, leader: null,
    warmup_bars: 0, warmup_capped: false, warmup_from_day_start: false, cards: [],
    unsupported_modes: [{ mode: "live", reason: "interval_unavailable" }],
  });
});

test("한글 배수에는 금액과 수량을 구별하는 단위가 필요하다", () => {
  const error = onlyError(vm.check(chart("signal a = close > 3만")));
  assert.equal(error.type, "E_LITERAL");
  assert.match(error.message, /3만원/);
  assert.match(error.message, /3만주/);
  const result = vm.check("stop_loss = 3%\n" + chart("if close > 3만원 and volume > 3만주 { buy(1주) }"));
  assert.deepEqual(result.errors, []);
  const units = result.cards.flatMap((card) => card.values.map((value) => value.unit));
  assert.deepEqual(units, ["만원", "만주", "%"]);
});

test("카드의 자리로 소스의 숫자를 바꿀 수 있다", () => {
  const source = [
    "// 한글과 😀 이모지도 한 칸으로 센다", `leader = "${LEADER}"`, "stop_loss = 3%", "on candle(1m) {",
    "    average = sma(close[1], 20)", "    if close > average * 1.5 and close > 80000KRW and within(stock.vi.started, 5m) { buy(10주) }", "}",
  ].join("\n");
  const result = vm.check(source);
  assert.deepEqual(result.errors, []);
  assert.deepEqual(result.leader, { code: LEADER, line: 2, column: 10, end_line: 2, end_column: 18 });
  const lines = source.split("\n");
  const found = result.cards.flatMap((card) => {
    let from = 0;
    return card.values.map((value) => {
      assert.equal(value.line, value.end_line);
      assert.equal([...lines[value.line - 1]].slice(value.column - 1, value.end_column - 1).join(""), value.text);
      // 화면은 카드의 글자에서도 같은 순서로 숫자를 찾는다.
      from = card.text.indexOf(value.text + value.unit, from);
      assert.notEqual(from, -1, `${card.text}에 ${value.text}${value.unit}`);
      return [value.text, value.unit];
    });
  });
  assert.deepEqual(found, [["1", ""], ["20", ""], ["1.5", ""], ["80000", "KRW"], ["5", "m"], ["3", "%"]]);
});

test("틀린 코드는 자리와 고칠 방법을 알려 준다", () => {
  const error = onlyError(vm.check("on candle(1m) {\n    if close > 1원 { buy(10주) }\n}"));
  assert.equal(error.type, "E_GUARD");
  assert.deepEqual([error.line, error.column], [2, 21]);
  assert.match(error.message, /stop_loss = 3%/);
});

test("예제는 모두 검사를 통과하고 계산된다", () => {
  const folder = path.join(here, "../examples");
  const bars = [barsOf([100, 102, 101, 103, 102, 99, 98, 104]), barsOf([100, 101, 103, 104], { code: CODE })];
  for (const { file, kind } of JSON.parse(readFileSync(path.join(folder, "index.json"), "utf8"))) {
    const source = readFileSync(path.join(folder, file), "utf8");
    assert.equal(vm.check(source).kind, kind, file);
    assert.deepEqual(evaluate(source, bars).errors, [], file);
  }
});

// ---------------------------------------------------------------- evaluate

test("선의 값은 봉과 같은 수이고 모르는 자리는 NaN이다", () => {
  const result = evaluate(chart(`average = sma(close[1], 3)\ndraw(average, "red")\npanel("Change") { draw(close vs last.close) }`), barsOf([100, 102, 101, 103, 102]));
  const [average, change] = result.plots;
  assert.deepEqual({ ...average, values: null }, { name: "average", color: "#E53935", panel: "", unit: "원", values: null });
  assert.ok(average.values instanceof Float64Array);
  assert.deepEqual([...average.values], [NaN, NaN, NaN, 101, 102]);
  assert.deepEqual([change.panel, change.unit, [...change.values]], ["Change", "%", [0, 2, 1, 3, 2]]);
  assert.notEqual(average.values.buffer, change.values.buffer, "화면으로 넘기려면 선마다 자기 버퍼가 있어야 한다");
  assert.equal(average.values.buffer.byteLength, 5 * 8);
});

test("표식, 기준선, 마지막 봉의 조건을 준다", () => {
  const source = chart(`fast = sma(close, 2)
    mark(cross_up(close, fast), "Up", "yellow", "star", low)
    mark(close < fast, "Down")
    line(100원, "red")
    panel("RSI") { line(70) }
    signal over = close >= 103원`);
  const result = evaluate(source, barsOf([100, 99, 103]));
  assert.deepEqual(result.markers, [
    { t: OPENING + 120, label: "Down", color: "", shape: "circle", price: null },
    { t: OPENING + 180, label: "Up", color: "#FDD835", shape: "star", price: 99 },
  ]);
  assert.deepEqual(result.hlines, [{ value: 100, color: "#E53935", panel: "", unit: "원" }, { value: 70, color: "", panel: "RSI", unit: "" }]);
  assert.deepEqual(result.conditions.find(({ text }) => text.startsWith("close >=")), { text: "close >= 103원", left: 103, right: 103, unit: "원", passed: true });
  assert.deepEqual(result.position, { shares: 0, avg_entry_price: null, return_pct: null });
});

test("칸의 순서와 모르는 칸은 상관없고, 필요한 칸이 없으면 알려 준다", () => {
  const bars = barsOf([100, 102]);
  const shuffled = { code: CODE, interval: "1m", columns: ["extra", "close", "t"], rows: bars.rows.map((row) => ["x", row[4], row[0]]) };
  assert.deepEqual(valuesOf(evaluate(chart("draw(close)"), shuffled)), [100, 102]);
  assert.match(onlyError(evaluate(chart("draw(volume)"), shuffled)).message, /volume/);
});

test("봉 길이는 코드와 달라도 되고 시각은 이어질 수 있다", () => {
  const source = chart("draw(sma(close, 2))");
  const daily = barsOf([100, 102, 104], { interval: "1d", step: DAY });
  assert.deepEqual(valuesOf(evaluate(source, daily)), [NaN, 101, 103]);
  const ticks = barsOf([100, 102, 104], { interval: "tick", step: 0 });
  assert.deepEqual(valuesOf(evaluate(source, ticks)), [NaN, 101, 103]);
  const backward = barsOf([100, 102], { step: -60 });
  assert.match(onlyError(evaluate(source, backward)).message, /2번째 봉.*시각 순서/);
});

test("하루의 값은 한국 날짜마다 새로 셈한다", () => {
  // 09:00에 시작한 정규장의 두 봉, 다음 날 08:00에 시작한 두 봉.
  const first = barsOf([100, 110]);
  const second = barsOf([90, 95], { from: OPENING + DAY - 3_600 });
  const bars = { ...first, rows: [...first.rows, ...second.rows] };
  const result = evaluate(chart("draw(day.open)\ndraw(day.high)\ndraw(day.low)\ndraw(day.volume)\ndraw(day.value)"), bars);
  assert.deepEqual(result.plots.map((plot) => [...plot.values]), [
    [100, 100, 90, 90], [100, 110, 90, 95], [100, 100, 90, 90], [10, 20, 10, 20], [1000, 2100, 900, 1850],
  ]);
  assert.equal(result.plots[4].unit, "원");
});

const TRADE = "stop_loss = 3%\non candle(1m) {\n    if close > sma(close[1], 3) { buy(10주) }\n}";
/** 명세 5.1의 일곱 봉. 여는 가격을 따로 적는다. */
const SEVEN = barsOf([100, 102, 101, 103, 102, 99, 98]);
[100, 100, 102, 101, 103, 101, 98].forEach((open, index) => { SEVEN.rows[index][1] = open; });

test("매매 전략은 현금 제한 없이 미리 돌려 본다", () => {
  const result = evaluate(TRADE, SEVEN);
  const market = { code: CODE, shares: 10, order_type: "market", limit_price: null, expires_t: null, fee: 0, tax: 0, unfilled: null, trade_no: null };
  assert.deepEqual(result.orders, [
    {
      ...market, side: "buy", reason: "strategy", ordered_t: OPENING + 240, signal_price: 103, filled_t: OPENING + 300, price: 103,
      conditions: [{ text: "close > sma(close[1], 3)", left: 103, right: 101, unit: "원", passed: true }],
    },
    {
      ...market, side: "sell", reason: "stop_loss", ordered_t: OPENING + 360, signal_price: 99, filled_t: OPENING + 420, price: 98,
      conditions: [{ text: "position.return_pct <= -3%", left: -3.8835, right: -3, unit: "%", passed: true }],
    },
  ]);
  assert.deepEqual(result.position, { shares: 0, avg_entry_price: null, return_pct: null });
  const holding = evaluate(TRADE, slice(SEVEN, 0, 5)).position;
  assert.deepEqual(holding, { shares: 10, avg_entry_price: 103, return_pct: -0.9709 });
});

test("체결되지 않은 주문은 까닭과 함께 준다", () => {
  const buyAt = (terms) => `stop_loss = 3%\non candle(1m) {\n    if close == 10000원 { buy(10주, ${terms}) }\n}`;
  const bars = barsOf([10_100, 10_000, 10_100, 10_100, 10_100, 10_100]);
  const [refused] = evaluate(buyAt("9995원"), bars).orders;
  assert.deepEqual([refused.unfilled, refused.near_prices, refused.filled_t, refused.price], ["invalid_price", [9_990, 10_000], null, null]);
  const expired = evaluate(buyAt("9900원, 2m"), bars).orders;
  assert.deepEqual(
    expired.map(({ unfilled, order_type, limit_price, ordered_t, expires_t, fee }) => [unfilled, order_type, limit_price, ordered_t, expires_t, fee]),
    [["expired", "limit", 9_900, OPENING + 120, OPENING + 240, 0]],
  );
  // 아직 기다리는 주문은 적지 않는다.
  assert.deepEqual(evaluate(buyAt("9900원, 2m"), slice(bars, 0, 3)).orders, []);
});

test("보유를 넣으면 그 보유로 조건만 보고 체결을 흉내 내지 않는다", () => {
  const source = "stop_loss = 3%\non candle(1m) {\n    if close > sma(close[1], 3) { buy(10주) }\n    if my.ratio >= 5% { sell(all) }\n}";
  const result = evaluate(source, SEVEN, { position: { shares: 4, avg_entry_price: 90 } });
  assert.deepEqual(result.orders, []);
  assert.deepEqual(result.position, { shares: 4, avg_entry_price: 90, return_pct: 8.8889 });
  assert.deepEqual(result.conditions.find(({ text }) => text.startsWith("my.")), { text: "my.ratio >= 5%", left: 8.8889, right: 5, unit: "%", passed: true });
});

test("기준 종목과 관계는 그때까지 알려진 것만 쓴다", () => {
  const source = `leader = "${LEADER}"\n${chart(`draw(leader.close)\ndraw(count(leader.suppliers))\nsignal inside = has(leader.suppliers, stock)`)}`;
  const stock = barsOf([10, 11, 12, 13]);
  const leader = barsOf([500, 600], { code: LEADER, step: 120 });
  const relations = [
    { known_at: OPENING + 240, suppliers: [], customers: null },
    { known_at: OPENING + 120, suppliers: [CODE, "990030", CODE], customers: null },
  ];
  const result = evaluate(source, [stock, leader], { relations });
  assert.deepEqual(valuesOf(result), [NaN, 500, 500, 600]);
  assert.deepEqual(valuesOf(result, 1), [NaN, 2, 2, 0]);
  assert.deepEqual(result.conditions.map(({ passed }) => passed), [false]);
  // 관계를 받지 못했으면 아니라고 하지 않고 모른다고 한다.
  assert.deepEqual(evaluate(source, [stock, leader]).conditions.map(({ passed }) => passed), [null]);
  assert.match(onlyError(evaluate(source, [stock], { relations })).message, new RegExp(`${LEADER}의 봉`));
  assert.match(onlyError(evaluate(source, [stock, stock], { relations })).message, new RegExp(`${LEADER}의 봉이 필요한데`));
});

test("매매 기록은 봉마다 모으고, 없음과 모름을 가린다", () => {
  const source = chart("draw(fill.buy_qty)\ndraw(fill.buy_price)\ndraw(fill.sell_qty)");
  const order = { code: CODE, side: "buy", shares: 10, filled_t: OPENING + 70, price: 100, reason: "strategy", unfilled: null, trade_no: 1 };
  const orders = [
    { ...order, shares: 30, filled_t: OPENING + 120, price: 104 }, order,
    { ...order, code: "990099" }, { ...order, filled_t: null, price: null, unfilled: "no_cash" },
  ];
  const bars = barsOf([100, 101, 102]);
  const all = (result) => result.plots.map((plot) => [...plot.values]);
  assert.deepEqual(all(evaluate(source, bars, { orders })), [[0, 40, 0], [NaN, 103, NaN], [0, 0, 0]]);
  assert.deepEqual(all(evaluate(source, bars, { orders: [] })), [[0, 0, 0], [NaN, NaN, NaN], [0, 0, 0]]);
  assert.deepEqual(all(evaluate(source, bars, { orders: null })), Array(3).fill([NaN, NaN, NaN]));
});

test("빈 봉도 계산한다", () => {
  const result = evaluate(chart("draw(close)\nsignal up = close > open"), barsOf([]));
  assert.deepEqual([result.ok, valuesOf(result), result.conditions], [true, [], []]);
});

test("0으로 나눈 봉만 비우고 같이 켠 선은 모두 그린다", () => {
  const source = chart("draw(1원 * (100원 / (close - 100원)))\ndraw(close)");
  const result = evaluate(source, barsOf([101, 100, 102]));
  assert.deepEqual([valuesOf(result), valuesOf(result, 1)], [[100, NaN, 50], [101, 100, 102]]);
});

test("실행하다 난 오류와 코드의 오류는 던지지 않고 알려 준다", () => {
  const huge = onlyError(evaluate(chart("draw(close * 9000000000)"), barsOf([1, 2000])));
  assert.deepEqual([huge.type, huge.line, huge.column], ["E_RUN", null, null]);
  assert.match(huge.message, /2번째 봉.*범위/);
  const wrong = onlyError(evaluate("on candle(1m) { draw(unknown) }", barsOf([1])));
  assert.deepEqual([wrong.type, wrong.line, wrong.column], ["E_NAME", 1, 22]);
  assert.match(onlyError(evaluate(chart(`signal a = market.name == "A"`), barsOf([1]))).message, /market\.name/);
});

test("모양이 틀린 요청도 던지지 않는다", () => {
  const good = { source: chart("draw(close)"), code: CODE, bars: [barsOf([1, 2])] };
  const row = good.bars[0].rows[0];
  const withRow = (cells) => ({ ...good, bars: [{ ...good.bars[0], rows: [cells] }] });
  const broken = [
    null, 3, [], {}, { ...good, source: 3 }, { ...good, code: null }, { ...good, bars: null }, { ...good, bars: [] },
    { ...good, bars: [{ ...good.bars[0], interval: "7분" }] }, { ...good, bars: [{ ...good.bars[0], columns: "t" }] },
    { ...good, bars: [{ ...good.bars[0], rows: [[1]] }] }, withRow([OPENING * 1000, ...row.slice(1)]), withRow([row[0], ...Array(3).fill(1), "100", ...row.slice(5)]),
    withRow([row[0], ...Array(3).fill(1), -100, ...row.slice(5)]), { ...good, bars: [barsOf([1], { code: "990011" })] },
    { ...good, position: { shares: -1, avg_entry_price: 1 } }, { ...good, relations: "없음" }, { ...good, orders: [{}] },
  ];
  for (const request of broken) {
    const result = vm.evaluate(request);
    assert.ok(onlyError(result).message.length > 5, JSON.stringify(request));
    assert.deepEqual([result.plots, result.position], [[], null]);
    assert.equal(vm.open(request).session, 0);
  }
});

// ---------------------------------------------------------------- 이어받기

const TEN = `leader = "${LEADER}"
stop_loss = 3%
on candle(1m) {
    fast = ema(close, 12)
    slow = ema(close, 26)
    middle = sma(close, 20)
    band = stdev(close, 20)
    draw(fast) draw(slow)
    draw(ema(fast - slow, 9))
    draw(middle + band * 2) draw(middle - band * 2)
    draw(rsi(close, 14)) draw(highest(high, 20)) draw(lowest(low, 20))
    draw(sma(volume, 20)) draw(day.value / day.volume) draw(leader.close)
    mark(cross_up(fast, slow), "Cross", "yellow", "circle")
    if cross_up(fast, slow) { buy(10주) }
    if cross_down(fast, slow) { sell(all) }
}`.replaceAll(") draw(", ")\n    draw(");

test("나누어 넣어도 한 번에 넣은 것과 같다", () => {
  const stock = madeUpBars(600, 7);
  const leader = madeUpBars(700, 11, { code: LEADER, from: OPENING - 6_000 });
  const whole = evaluate(TEN, [stock, leader]);
  assert.deepEqual(whole.errors, []);
  assert.ok(whole.orders.length > 10 && whole.markers.length > 5);

  // 기준 종목의 첫 200봉이 종목의 100번째 봉과 같은 때 끝난다. 그 뒤로는 앞으로 올 봉까지 미리 넣어 본다.
  const { session, result } = vm.open({ source: TEN, code: CODE, bars: [slice(stock, 0, 100), slice(leader, 0, 200)] });
  const parts = [plain(result)];
  let sent = 100;
  for (const size of [1, 2, 0, 97, 200, 200]) {
    const forming = slice(stock, sent, sent + 1);
    const before = plain(vm.peek(session, [forming, leader]));
    // 만들어지는 봉은 값이 계속 바뀐다. 아무리 봐도 다음 계산에 남지 않는다.
    const jumped = { ...forming, rows: forming.rows.map((row) => row.with(4, 1).with(3, 1)) };
    if (forming.rows.length) vm.peek(session, [jumped, leader]);
    assert.deepEqual(plain(vm.peek(session, [forming, leader])), before);
    parts.push(plain(vm.push(session, [slice(stock, sent, sent + size), leader])));
    sent += size;
  }
  assert.equal(sent, 600);
  vm.close(session);
  const joined = parts.reduce((a, b) => ({
    ...b, hlines: a.hlines, markers: [...a.markers, ...b.markers], orders: [...a.orders, ...b.orders],
    plots: a.plots.map((plot, index) => ({ ...plot, values: [...plot.values, ...b.plots[index].values] })),
  }));
  assert.deepEqual(joined, plain(whole));
});

test("peek은 그 봉을 넣은 것과 같은 답을 준다", () => {
  const stock = madeUpBars(200, 3);
  const leader = madeUpBars(200, 5, { code: LEADER });
  const { session } = vm.open({ source: TEN, code: CODE, bars: [slice(stock, 0, 150), leader] });
  for (let index = 150; index < 200; index += 1) {
    const bar = [slice(stock, index, index + 1), leader];
    assert.deepEqual(plain(vm.peek(session, bar)), plain(vm.push(session, bar)));
  }
  vm.close(session);
});

test("이어받던 계산이 없으면 던지고, 시작하지 못한 계산은 까닭을 준다", () => {
  assert.throws(() => vm.push(12_345, [barsOf([1])]), /open으로 다시 시작/);
  const { session, result } = vm.open({ source: "on", code: CODE, bars: [barsOf([1])] });
  assert.equal(session, 0);
  assert.equal(onlyError(result).type, "E_SYNTAX");
  assert.equal(vm.push(session, [barsOf([1])]).ok, false);
  const opened = vm.open({ source: chart("draw(close)"), code: CODE, bars: [barsOf([1])] });
  vm.close(opened.session);
  vm.close(opened.session);
  assert.throws(() => vm.peek(opened.session, [barsOf([1])]), /open으로 다시 시작/);
});

test("멈춘 계산은 이어 가지 않지만 다른 계산은 이어 간다", () => {
  const source = chart("draw(close * 900000000)"); // 100,000원이면 범위를 넘는다
  const { session: broken } = vm.open({ source, code: CODE, bars: [barsOf([101])] });
  const { session: healthy } = vm.open({ source, code: CODE, bars: [barsOf([101])] });
  const next = (close) => [barsOf([close], { from: OPENING + 60 })];
  assert.equal(vm.peek(broken, next(100000)).ok, false);
  assert.equal(vm.peek(broken, next(102)).ok, true, "만들어지는 봉의 오류는 남지 않는다");
  assert.equal(vm.push(broken, next(100000)).ok, false);
  assert.equal(vm.push(broken, next(102)).ok, false);
  assert.deepEqual(valuesOf(vm.push(healthy, next(102))), [91800000000]);
  vm.close(broken);
  vm.close(healthy);
});

test("오래 켜 두어도 메모리가 늘지 않는다", () => {
  const stock = madeUpBars(1_001, 13);
  const leader = madeUpBars(1_001, 17, { code: LEADER });
  const request = { source: TEN, code: CODE, bars: [slice(stock, 0, 1_000), slice(leader, 0, 1_000)] };
  const { session } = vm.open(request);
  const forming = [slice(stock, 1_000, 1_001), leader];
  for (let index = 0; index < 10; index += 1) vm.peek(session, forming);
  const size = memory.buffer.byteLength;
  for (let index = 0; index < 10_000; index += 1) vm.peek(session, forming);
  assert.equal(memory.buffer.byteLength, size, "peek 10,000번");
  for (let index = 0; index < 100; index += 1) vm.close(vm.open(request).session);
  const settled = memory.buffer.byteLength;
  for (let index = 0; index < 100; index += 1) vm.close(vm.open(request).session);
  assert.equal(memory.buffer.byteLength, settled, "열고 닫기");
  vm.close(session);
});

test("VM이 멈추면 알아들을 말로 던지고 다시 띄운다", async () => {
  // 메모리가 모자랄 때처럼 check에서 늘 멈추는 가장 작은 모듈이다.
  const text = (name) => [name.length, ...Buffer.from(name)];
  const section = (id, ...body) => [id, body.length, ...body];
  const stuck = Uint8Array.from([
    0, 0x61, 0x73, 0x6d, 1, 0, 0, 0,
    ...section(1, 2, 0x60, 1, 0x7f, 1, 0x7f, 0x60, 1, 0x7f, 0),
    ...section(3, 2, 0, 1),
    ...section(5, 1, 0, 1),
    ...section(7, 3, ...text("memory"), 2, 0, ...text("reserve"), 0, 0, ...text("check"), 0, 1),
    ...section(10, 2, 4, 0, 0x41, 0, 0x0b, 3, 0, 0x00, 0x0b),
  ]);
  const broken = await loadAlchemy(stuck);
  assert.throws(() => broken.check("a"), /계산하다가 멈췄습니다/);
  assert.throws(() => broken.check("a"), /계산하다가 멈췄습니다/);
});

// ---------------------------------------------------------------- 백테스트

const rfc3339 = (seconds) => `${new Date((seconds + 9 * 3_600) * 1_000).toISOString().slice(0, 19)}+09:00`;
const candlesOf = (bars) => bars.rows.map(([t, open, high, low, close, volume, value, , prevClose]) => ({
  code: bars.code, time: rfc3339(t - 60), bar_close_time: rfc3339(t), open, high, low, close, volume, traded_value: value, prev_close: prevClose,
}));

test("명세 10.4의 예를 돌린다", () => {
  const request = {
    source: "on candle(1m) { signal up = close > open }", codes: [CODE], cash: 1_000_000,
    candles: [{ code: CODE, time: "2026-12-24T09:00:00+09:00", bar_close_time: "2026-12-24T09:01:00+09:00", open: 100, high: 103, low: 99, close: 102, volume: 10, traded_value: 1010, prev_close: 98 }],
  };
  const report = vm.run(request);
  assert.deepEqual(report.signals, [{ code: CODE, bar_close_time: "2026-12-24T09:01:00+09:00", name: "up" }]);
  assert.deepEqual([report.ok, report.kind, report.code, report.fills], [true, "chart", CODE, []]);
  assert.deepEqual(report.equity, [{ bar_close_time: "2026-12-24T09:01:00+09:00", value: 1_000_000 }]);
  // 첫 줄에 chart를 적은 전략에는 계좌가 없다(명세 4.10, X19).
  assert.deepEqual(vm.run({ ...request, source: `chart\n${request.source}` }).equity, []);
  assert.match(onlyError(vm.run({ ...request, leader: LEADER })).message, /leader = /);
  assert.match(onlyError(vm.run({ ...request, codes: [CODE, "990030"] })).message, /990030/);
  assert.match(onlyError(vm.run({ ...request, cash: 0 })).message, /cash/);
});

/** 네이티브 프로그램으로 같은 봉을 돌린다. */
function runNative(source, columns, rows, options = []) {
  const strategy = path.join(scratch, "strategy.alc");
  const table = path.join(scratch, "bars.tsv");
  writeFileSync(strategy, source);
  writeFileSync(table, [columns, ...rows].map((cells) => cells.map((cell) => cell ?? "").join("\t")).join("\n") + "\n");
  return JSON.parse(execFileSync(nativeVm, [strategy, table, "--json", ...options], { maxBuffer: 1 << 28 }));
}

test("네이티브와 브라우저의 백테스트 결과가 같다(A-03)", () => {
  const codes = [CODE, "990030", "990040"];
  const stocks = codes.map((code, index) => madeUpBars(500, 21 + index, { code }));
  const leader = madeUpBars(500, 31, { code: LEADER });
  const relations = [{ known_at: OPENING, suppliers: [CODE, "990040"], customers: [] }];
  const source = `leader = "${LEADER}"
stop_loss = 0.4%
on candle(1m) {
    average = sma(close, 5)
    spread = stdev(close, 20)
    draw(average, "blue")
    draw(average + spread)
    draw(leader.close vs leader.last.close)
    mark(close > average, "Above", "yellow", "circle", high)
    line(50000원)
    signal inside = has(leader.suppliers, stock)
    if close > average and leader.close > leader.close[1] { buy(10주) }
    if close < average - spread / 2 { sell(half, close + 200원, 3m) }
}`;
  const trace = { code: "990040", from: rfc3339(OPENING + 6_000), to: rfc3339(OPENING + 9_000) };
  const report = vm.run({ source, codes, cash: 1_200_000, fee_pct: 0.015, tax_pct: 0.2, trace, relations, candles: [leader, ...stocks].flatMap(candlesOf).reverse() });
  assert.deepEqual(report.errors, []);
  const reasons = new Set([...report.fills, ...report.unfilled].map(({ reason }) => reason));
  for (const reason of ["strategy", "stop_loss", "no_cash", "expired", "invalid_price"]) assert.ok(reasons.has(reason), `${reason}이 시험에 들어 있어야 한다`);
  assert.equal(report.trace.length, 51);

  const columns = ["bar_close_time", "stock.ticker", "open", "high", "low", "close", "leader.close", "leader.prev_day_close", "leader.suppliers"];
  const rows = stocks[0].rows.flatMap((_, index) => stocks.map(({ code, rows: own }) => {
    const [t, open, high, low, close] = own[index];
    return [t, code, open, high, low, close, leader.rows[index][4], leader.rows[index][8], JSON.stringify(relations[0].suppliers)];
  }));
  const options = ["--cash", "1200000", "--fee", "0.015", "--tax", "0.2", "--trace", trace.code, String(OPENING + 6_000), String(OPENING + 9_000)];
  assert.deepEqual(runNative(source, columns, rows, options), report);
});

test("차트의 값도 네이티브와 같다(A-03)", () => {
  const stock = madeUpBars(800, 41);
  stock.rows[300][4] = null;
  const source = chart(`fast = ema(close, 12)
    draw(fast)
    draw(rsi(close, 14))
    draw(sma(close, 20) + stdev(close, 20) * 2)
    draw(close vs last.close)
    draw(highest(high, 30))`);
  const columns = ["bar_close_time", "high", "close", "prev_day_close"];
  const report = runNative(source, columns, stock.rows.map((row) => [row[0], row[2], row[4], row[8]]));
  const drawn = evaluate(source, stock);
  assert.deepEqual(
    drawn.plots.map((plot) => [...plot.values]),
    report.plots.map((plot) => plot.points.map(({ value }) => value ?? NaN)),
  );
});
