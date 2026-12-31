import { useEffect, useMemo, useRef, useState } from 'react';
import { canRunVm, vmLines } from '../api/vm';
import { CLOSE, HIGH, LOW, OPEN, TIME, VALUE, VOLUME, type Bars } from './bars';
import { planOf, studyKey, type StudyLines, type StudyPlan } from './studyCode';
import type { Study } from './studies';

const FIELDS = [OPEN, HIGH, LOW, CLOSE, VOLUME, VALUE] as const;

function pricesOf(bars: Bars): Float64Array {
  const out = new Float64Array(bars.length * FIELDS.length);
  for (let i = 0, at = 0; i < bars.length; i++) for (const field of FIELDS) out[at++] = bars[i]![field];
  return out;
}

async function compute(plan: StudyPlan, bars: Bars): Promise<StudyLines> {
  const drawn = await vmLines(plan.source, pricesOf(bars));
  const lines = new Map<string, Float64Array[]>();
  let at = 0;
  for (const slot of plan.slots) lines.set(slot.key, drawn.slice(at, (at += slot.lines)));
  if (at !== drawn.length) throw new Error('VM 이 낸 선의 수가 지표와 맞지 않아요.');
  return { times: Float64Array.from(bars, (bar) => bar[TIME]), lines };
}

let warned = false;

/**
 * 켜 둔 지표를 브라우저의 VM 으로 계산한다(#139). 봉이나 지표가 바뀔 때마다 다시 계산하고, 계산하는 동안에는 앞의 답을 준다.
 * 아직 답이 없으면 null, VM 을 쓸 수 없거나 계산하지 못했으면 undefined 다. undefined 면 차트가 직접 계산한다.
 * chart 는 어느 차트의 봉인지 알아보는 이름(종목과 봉의 길이)이다. 바뀌면 앞 차트의 답을 쓰지 않는다.
 */
export function useStudyLines(chart: string, bars: Bars, studies: readonly Study[] | undefined): StudyLines | null | undefined {
  // 지표 목록은 그릴 때마다 새로 만들어지기도 해서, 내용이 같으면 같은 계획을 쓴다
  const same = (studies ?? []).map(studyKey).join('\n');
  const plan = useMemo(() => planOf(studies ?? []), [same]);
  const [answer, setAnswer] = useState<{ chart: string; lines: StudyLines | 'failed' } | null>(null);
  const work = useRef<{ busy: boolean; next: (() => void) | null; gone: boolean }>({ busy: false, next: null, gone: false });

  useEffect(() => {
    const state = work.current;
    state.gone = false;
    return () => void (state.gone = true);
  }, []);

  useEffect(() => {
    if (!plan || !bars.length || !canRunVm()) return;
    const state = work.current;
    const run = () => {
      state.busy = true;
      compute(plan, bars)
        .then((lines) => !state.gone && setAnswer({ chart, lines }), (e: unknown) => {
          if (!warned) console.warn('지표를 VM 으로 계산하지 못해 화면이 직접 계산해요.', e);
          warned = true;
          if (!state.gone) setAnswer({ chart, lines: 'failed' });
        })
        .finally(() => {
          state.busy = false;
          const next = state.next;
          state.next = null;
          if (!state.gone) next?.();
        });
    };
    // 계산이 끝나기 전에 봉이 또 바뀌면 가장 새것만 남겨 두었다가 이어서 계산한다
    if (state.busy) state.next = run;
    else run();
  }, [chart, plan, bars]);

  if (!plan || !canRunVm()) return undefined;
  if (answer?.chart !== chart) return null;
  return answer.lines === 'failed' ? undefined : answer.lines;
}
