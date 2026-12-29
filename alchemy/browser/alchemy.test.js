// 만들어 둔 alchemy.wasm이 예제의 정답과 같은 결과를 내는지 본다. 실행: node --test alchemy/browser/alchemy.test.js
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

import { createAlchemy } from './alchemy.js';

const alchemy = await createAlchemy(await readFile(new URL('alchemy.wasm', import.meta.url)));
const readExample = (name) => readFile(new URL(`../examples/supplier/${name}`, import.meta.url), 'utf8');
const isoOf = (seconds) => new Date(seconds * 1000).toISOString();

async function readCandles(code) {
  const rows = (await readExample(`${code}.tsv`)).trim().split('\n').slice(1);
  return rows.map((row) => {
    const [time, close_time, open, high, low, close, volume, prev_close] = row.split('\t').map(Number);
    return { code, time: isoOf(time), bar_close_time: isoOf(close_time), open, high, low, close, volume, traded_value: 0, prev_close };
  });
}

test('공급사 전략의 체결이 정답과 같다', async () => {
  const relations = (await readExample('relations.jsonl')).trim().split('\n').map((line) => JSON.parse(line));
  const result = await alchemy.run({
    source: await readExample('supplier.alc'),
    codes: ['042700'],
    leader: '000660',
    cash: 10_000_000,
    candles: [...(await readCandles('000660')), ...(await readCandles('042700'))],
    relations: relations.filter((line) => line.leader === '000660'),
  });
  assert.deepEqual(result.errors, []);
  assert.deepEqual(result.fills.map((fill) => [fill.side, fill.price]), [['buy', 80_400], ['sell', 79_100]]);
});

test('틀린 코드는 줄과 칸을 알려 준다', async () => {
  const result = await alchemy.check('guard { stop_loss = 3% }\non candle(1m) {\n    if nothing > 1 { buy(1주) }\n}\n');
  assert.equal(result.ok, false);
  assert.deepEqual([result.errors[0].line, result.errors[0].type], [3, 'E_NAME']);
});
