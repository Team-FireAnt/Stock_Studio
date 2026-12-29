// @ts-ignore 화면 코드에는 node 의 타입을 넣지 않는다
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { createAlchemy } from '../../../alchemy/browser/alchemy.js';
import { linesOf } from '../api/vmLines';
import type { BarTuple } from '../api/types';
import { CLOSE, column, VOLUME } from './bars';
import * as maths from './maths';
import { buildModel } from './model';
import { planOf, studyKey, VM_LINES, type StudyLines } from './studyCode';
import { newStudy, type Study } from './studies';

const vm = createAlchemy(readFileSync(new URL('../../../alchemy/browser/alchemy.wasm', import.meta.url)) as BufferSource);

/** 오르내리는 봉 n개. 09:00 부터 1분에 하나다 */
function wavy(n: number, start = 1_798_070_400): BarTuple[] {
  let price = 80_000;
  return Array.from({ length: n }, (_, i) => {
    price += Math.round((Math.sin(i / 7) + Math.cos(i / 3)) * 100);
    return [start + i * 60, price - 50, price + 100, price - 100, price, 100 + (i % 9) * 13, price * 100, start + (i + 1) * 60] as BarTuple;
  });
}
const pricesOf = (bars: BarTuple[]) => Float64Array.from(bars.flatMap((b) => [b[1], b[2], b[3], b[4], b[5], b[6]]));

async function compute(studies: Study[], bars: BarTuple[]): Promise<StudyLines> {
  const plan = planOf(studies)!;
  const drawn = await linesOf(await vm, plan.source, pricesOf(bars));
  const lines = new Map<string, Float64Array[]>();
  let at = 0;
  for (const slot of plan.slots) lines.set(slot.key, drawn.slice(at, (at += slot.lines)));
  expect(at).toBe(drawn.length);
  return { times: Float64Array.from(bars, (b) => b[0]), lines };
}

/** 값없음인 자리가 같고, 값은 VM 이 소수 여섯 자리까지만 세는 만큼만 다르다 */
function expectSame(got: Float64Array, want: Float64Array, within = 1e-3) {
  expect(got.length).toBe(want.length);
  for (let i = 0; i < want.length; i++) {
    if (Number.isNaN(want[i]!)) expect(Number.isNaN(got[i]!), `자리 ${i}`).toBe(true);
    else expect(Math.abs(got[i]! - want[i]!), `자리 ${i}`).toBeLessThan(within);
  }
}

const STUDIES = [
  newStudy('sma', { length: 5 }), newStudy('ema', { length: 20 }), newStudy('bollinger'), newStudy('vwap'),
  newStudy('volume'), newStudy('rsi'), newStudy('macd'),
];

describe('차트의 지표를 VM 코드로', () => {
  it('켜 둔 지표를 plot 으로 옮긴다. VWAP 은 옮기지 못한다', () => {
    const plan = planOf(STUDIES)!;
    expect(plan.source.match(/plot\(/g)).toHaveLength(8);
    expect(plan.slots.map((s) => s.lines)).toEqual([1, 1, 1, 1, 1, 3]);
    expect(plan.slots.map((s) => s.key)).toEqual(STUDIES.filter((s) => s.kind !== 'vwap').map(studyKey));
    expect(planOf([newStudy('vwap')])).toBeNull();
    expect(planOf([])).toBeNull();
  });

  it('VM 이 낸 값이 화면이 직접 계산한 값과 같다', async () => {
    const bars = wavy(400);
    const closes = column(bars, CLOSE);
    const { lines } = await compute(STUDIES, bars);
    const of = (kind: Study['kind']) => lines.get(studyKey(STUDIES.find((s) => s.kind === kind)!))!;
    expectSame(of('sma')[0]!, maths.sma(closes, 5));
    expectSame(of('ema')[0]!, maths.ema(closes, 20));
    expectSame(of('bollinger')[0]!, maths.sma(closes, 20));
    expectSame(of('volume')[0]!, maths.sma(column(bars, VOLUME), 20));
    expectSame(of('rsi')[0]!, maths.rsi(closes, 14));
    const macd = maths.macd(closes, 12, 26, 9);
    expectSame(of('macd')[0]!, macd.line);
    expectSame(of('macd')[1]!, macd.signal);
    expectSame(of('macd')[2]!, macd.gap);
  });

  it('지표마다 VM 이 내는 선의 수가 정해 둔 것과 같다', async () => {
    for (const study of STUDIES.filter((s) => s.kind !== 'vwap')) {
      const { lines } = await compute([study], wavy(60));
      expect(lines.get(studyKey(study))).toHaveLength(VM_LINES[study.kind]);
    }
  });
});

describe('VM 이 계산한 선을 차트에 얹기', () => {
  const sma5 = newStudy('sma', { length: 5 });
  const model = (bars: BarTuple[], lines?: StudyLines | null) => buildModel({ symbol: 'X', tf: '1m', bars, studies: [sma5], lines });
  const drawn = (bars: BarTuple[], lines?: StudyLines | null) => model(bars, lines).panes[0]!.layers[0]!.lines[0]!.values;

  it('VM 의 답을 주면 그 값을 그리고, 주지 않으면 화면이 계산한다', async () => {
    const bars = wavy(50);
    const lines = await compute([sma5], bars);
    expect([...drawn(bars, lines)]).toEqual([...lines.lines.get(studyKey(sma5))![0]!]);
    expectSame(drawn(bars), maths.sma(column(bars, CLOSE), 5), 1e-9);
  });

  it('답이 오기 전에는 그리지 않는다', () => {
    expect([...drawn(wavy(10), null)].every(Number.isNaN)).toBe(true);
  });

  it('계산한 뒤에 새 봉이 붙거나 옛 봉을 더 읽어도, 겹치는 봉의 값은 제자리에 둔다', async () => {
    const all = wavy(60);
    const lines = await compute([sma5], all.slice(10, 50));
    const got = drawn(all, lines);
    const from = lines.lines.get(studyKey(sma5))![0]!;
    expect(Number.isNaN(got[9]!)).toBe(true);
    expect(got[14]).toBe(from[4]);
    expect(got[49]).toBe(from[39]);
    expect(Number.isNaN(got[50]!)).toBe(true);
    expect([...drawn(all.slice(20, 30), lines)]).toEqual([...from.subarray(10, 20)]);
  });

  it('지표의 값을 바꾸면 앞의 답을 쓰지 않는다', async () => {
    const bars = wavy(30);
    const lines = await compute([sma5], bars);
    const changed = buildModel({ symbol: 'X', tf: '1m', bars, studies: [{ ...sma5, params: { length: 9 } }], lines });
    expect([...changed.panes[0]!.layers[0]!.lines[0]!.values].every(Number.isNaN)).toBe(true);
  });
});
