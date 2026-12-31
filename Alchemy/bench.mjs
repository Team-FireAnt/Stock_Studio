// 속도와 메모리를 잰다. ./build.sh로 만든 뒤 `node bench.mjs`로 돌린다. 15초쯤 걸리고 임시 폴더에 50MB쯤 썼다가 지운다.
// 종목 코드와 가격은 모두 지어낸 것이다. 씨앗이 정해져 있어 언제나 같은 봉이 나온다.

import { spawn, spawnSync } from "node:child_process";
import { closeSync, mkdtempSync, openSync, readFileSync, rmSync, writeFileSync, writeSync } from "node:fs";
import { cpus, loadavg, tmpdir } from "node:os";
import path from "node:path";
import { loadAlchemy } from "./browser/alchemy.js";

const here = import.meta.dirname;
const scratch = mkdtempSync(path.join(tmpdir(), "alchemy-bench-"));
process.on("exit", () => rmSync(scratch, { recursive: true, force: true }));

const STOCKS = Array.from({ length: 10 }, (_, index) => `99001${index}`);
const OPENING = Date.parse("2026-01-01T09:00:00+09:00") / 1000;
const BARS_A_DAY = 390;

/** 장마다 390개씩 이어지는 1분봉. [마감 시각, 시, 고, 저, 종, 거래량] */
function* madeUpBars(count, seed) {
  let state = seed;
  const random = (end) => {
    state = (Math.imul(state, 1_103_515_245) + 12_345) >>> 0;
    return Math.floor((state / 2 ** 32) * end);
  };
  for (let index = 0, close = 50_000; index < count; index += 1) {
    const time = OPENING + Math.floor(index / BARS_A_DAY) * 86_400 + ((index % BARS_A_DAY) + 1) * 60;
    const open = close;
    close = Math.max(20_000, open + (random(9) - 4) * 50);
    yield [time, open, Math.max(open, close) + random(3) * 50, Math.min(open, close) - random(3) * 50, close, 1 + random(5_000)];
  }
}

function writeTable(stocks, days) {
  const file = path.join(scratch, `${stocks.length}x${days}.tsv`);
  const out = openSync(file, "w");
  writeSync(out, "bar_close_time\topen\thigh\tlow\tclose\tvolume\tstock.ticker\n");
  const series = stocks.map((_, index) => madeUpBars(days * BARS_A_DAY, index + 1));
  for (let day = 0; day < days; day += 1) {
    let text = "";
    for (let bar = 0; bar < BARS_A_DAY; bar += 1) {
      series.forEach((bars, index) => (text += `${bars.next().value.join("\t")}\t${stocks[index]}\n`));
    }
    writeSync(out, text);
  }
  closeSync(out);
  return file;
}

const median = (numbers) => numbers.toSorted((a, b) => a - b)[numbers.length >> 1];
const slowest = (numbers) => numbers.toSorted((a, b) => a - b)[Math.floor(numbers.length * 0.99)];
const isMac = process.platform === "darwin";

/** 프로그램을 켜서 파일을 읽고 JSON을 다 쓸 때까지. */
function timeProgram(name, source, table, options) {
  const strategy = path.join(scratch, "strategy.alc");
  writeFileSync(strategy, source);
  const vm = path.join(here, "target/release/alchemy-vm");
  const seconds = [];
  let used;
  for (let round = 0; round < 7; round += 1) {
    const from = performance.now();
    used = spawnSync("/usr/bin/time", [isMac ? "-l" : "-v", vm, strategy, table, "--json", ...options], { maxBuffer: 2 ** 30 });
    seconds.push((performance.now() - from) / 1000);
    if (used.status !== 0) throw new Error(used.stderr.toString());
  }
  const report = JSON.parse(used.stdout);
  const memory = used.stderr.toString().match(isMac ? /(\d+)\s+maximum resident/ : /Maximum resident.*: (\d+)/)[1];
  const megabytes = (memory / (isMac ? 2 ** 20 : 2 ** 10)).toFixed(0);
  console.log(`| ${name} | ${median(seconds).toFixed(2)}초 | ${Math.min(...seconds).toFixed(2)}초 | ${megabytes}MB | 체결 ${report.fills.length}건 |`);
}

const TRADE = `trade
guard { stop_loss = 3% }

on candle(1m) {
    if close > highest(high[1], 20) and volume > sma(volume[1], 20) * 1.5 { buy(10주) }
    if close < sma(close, 20) { sell(position.shares) }
}
`;
const FIVE = `on candle(1m) {
    signal a = sma(close, 20) > ema(close, 12) and rsi(close, 14) > 80 and high > highest(high[1], 60) and low > lowest(low, 60)
}
`;
const LONG = "on candle(1m) {\n    signal a = close >= highest(high, 5000)\n}\n";

console.log(`${cpus()[0].model} ${cpus().length}코어, node ${process.version}, 재기 전 부하 ${loadavg()[0].toFixed(1)}\n`);
console.log("| 명령줄 VM | 가운데값 | 가장 빠를 때 | 메모리 | |\n|---|---:|---:|---:|---|");
const year = writeTable(STOCKS, 245);
const money = ["--cash", "100000000", "--fee", "0.015", "--tax", "0.18", "--no-drawings"];
timeProgram("1년 × 10종목 955,500봉, 지표 3개, 현금", TRADE, year, money);
timeProgram("위와 같고 서버의 백테스트 옵션", TRADE, year, [...money, "--hits", "--progress", "--trade-from", `${OPENING + 86_400}`]);
rmSync(year);
const longer = writeTable(STOCKS, 250);
timeProgram("10종목 975,000봉, 지표 5개, 체결 없음", FIVE, longer, ["--cash", "100000000"]);
rmSync(longer);
const one = writeTable(STOCKS.slice(0, 1), 250);
timeProgram("1종목 97,500봉, 지표 5개, 체결 없음", FIVE, one, []);
timeProgram("1종목 97,500봉, highest(high, 5000)", LONG, one, []);

// ---------------------------------------------------------------- 장중

/** 서버가 켜 둔 것처럼 열 종목의 봉을 1분치씩 넣는다. 답이 모두 올 때까지의 시간과 프로그램이 쓰는 메모리를 잰다. */
async function timeStream(name, conditions, minutes) {
  const strategy = path.join(scratch, "strategy.alc");
  writeFileSync(strategy, `guard { stop_loss = 3% }\non candle(1m) {\n    if ${conditions} { buy(10주) }\n}\n`);
  const child = spawn(path.join(here, "target/release/alchemy-vm"), [strategy, "--stream", "--external-fills", "--no-drawings"], { stdio: ["pipe", "pipe", "inherit"] });
  let waiting = 0;
  let told;
  child.stdout.on("data", (chunk) => {
    for (const byte of chunk) waiting -= byte === 10;
    if (waiting === 0) told();
  });
  const ask = (text, answers) =>
    new Promise((resolve) => {
      [waiting, told] = [answers, resolve];
      child.stdin.write(text);
    });
  const megabytes = () => Number(spawnSync("ps", ["-o", "rss=", "-p", child.pid]).stdout) / 1024;
  await ask("bar_close_time\topen\thigh\tlow\tclose\tvolume\tstock.ticker\n", 1);
  const before = megabytes();
  const series = STOCKS.map((_, index) => madeUpBars(minutes, index + 1));
  const spent = [];
  for (let minute = 0; minute < minutes; minute += 1) {
    const text = series.map((bars, index) => `${bars.next().value.join("\t")}\t${STOCKS[index]}\n`).join("");
    const from = performance.now();
    await ask(text, STOCKS.length);
    if (minute >= minutes - 1_000) spent.push(performance.now() - from);
  }
  console.log(`| ${name} | ${median(spent).toFixed(2)}ms | ${slowest(spent).toFixed(2)}ms | ${before.toFixed(1)}MB | ${megabytes().toFixed(1)}MB |`);
  child.stdin.end();
}

console.log("\n| 장중, 열 종목의 새 봉 한 묶음 | 가운데값 | 느린 1% | 켰을 때 메모리 | 봉을 넣은 뒤 |\n|---|---:|---:|---:|---:|");
await timeStream("지표 5개", "sma(close, 20) > ema(close, 12) and rsi(close, 14) > 80 and high > highest(high, 60) and low < lowest(low, 60)", 3_000);
await timeStream("5,000봉 지표 4개(R12의 후보 한도)", ["open", "high", "low", "volume"].map((field) => `${field} < sma(${field}, 5000) * 0.1`).join(" and "), 6_000);

// ---------------------------------------------------------------- 브라우저 VM

const vm = await loadAlchemy(readFileSync(path.join(here, "browser/alchemy.wasm")));
const CHART = `chart

on candle(1m) {
    middle = sma(close, 20)
    width = stdev(close, 20) * 2
    plot(sma(close, 5))
    plot(middle)
    plot(sma(close, 60))
    plot(ema(close, 20))
    plot(middle + width)
    plot(middle - width)
    plot(highest(high[1], 20))
    panel("RSI") {
        plot(rsi(close, 14))
    }
    macd = ema(close, 12) - ema(close, 26)
    panel("MACD") {
        plot(macd)
        plot(ema(macd, 9))
    }
    panel("거래량") {
        plot(sma(volume, 20))
    }
}
`;
const columns = ["t", "open", "high", "low", "close", "volume", "value", "session", "prev_close"];
const rows = Array.from(madeUpBars(1_001, 1), (bar) => [...bar, bar[4] * bar[5], "regular", 50_000]);
const barsOf = (from, to) => [{ code: STOCKS[0], interval: "1m", columns, rows: rows.slice(from, to) }];
const request = { source: CHART, code: STOCKS[0], bars: barsOf(0, 1_000), relations: null, position: null, orders: null };

/** 앞의 1/5은 예열이다. */
function timeCall(name, times, call) {
  const spent = [];
  for (let round = 0; round < times * 1.25; round += 1) {
    const from = performance.now();
    if (!call().ok) throw new Error(name);
    if (round >= times / 4) spent.push(performance.now() - from);
  }
  console.log(`| ${name} | ${median(spent).toFixed(3)}ms | ${slowest(spent).toFixed(3)}ms |`);
}

console.log("\n| 브라우저 VM(node에서 잼) | 가운데값 | 느린 1% |\n|---|---:|---:|");
timeCall("check, 지표 11개", 2_000, () => vm.check(CHART));
timeCall("evaluate, 1,000봉, 지표 11개, 선 11개", 400, () => vm.evaluate(request));
const { session } = vm.open(request);
timeCall("peek, 봉 하나", 20_000, () => vm.peek(session, barsOf(1_000, 1_001)));
let next = 0;
timeCall("push, 봉 하나", 5_000, () => {
  const [bars] = barsOf(1_000, 1_001);
  bars.rows = [[rows[1_000][0] + 60 * next++, ...rows[1_000].slice(1)]];
  return vm.push(session, [bars]);
});
vm.close(session);
