import { STUDIES, type Study, type StudyKind } from './studies';

/**
 * 차트의 지표 메뉴에서 켠 지표를 Alchemy 코드로 옮긴다(#139). 그 코드를 브라우저의 VM 이 돌려서, 전략의 sma(close, 20) 과
 * 메뉴의 이동평균 20 이 같은 계산에서 나온다. VM 에 없는 계산(표준편차, 하루 누적)은 옮기지 못해 화면이 계산한다.
 */

/** VM 이 지표 하나에 내는 선의 수. 볼린저밴드는 가운데 선만, VWAP 은 아무것도 내지 못한다 */
export const VM_LINES: Record<StudyKind, number> = { sma: 1, ema: 1, bollinger: 1, volume: 1, rsi: 1, macd: 3, vwap: 0 };

/** 지표와 그 값이 바뀌면 달라지는 이름. 계산해 둔 선이 지금의 지표 것인지 알아볼 때 쓴다 */
export const studyKey = ({ id, kind, params }: Study) => [id, kind, ...STUDIES[kind].params.map((p) => params[p.key] ?? p.initial)].join(' ');

/** VM 이 계산한 지표의 선. times 는 계산에 넣은 봉들의 시작 시각이고, 선의 값은 그 봉들과 한 줄로 맞는다 */
export interface StudyLines {
  times: Float64Array;
  /** studyKey → 그 지표의 선들 */
  lines: Map<string, Float64Array[]>;
}

export interface StudyPlan {
  /** VM 에 넣을 코드. plot 을 적은 순서가 slots 의 순서다 */
  source: string;
  /** 지표마다 몇 개의 선을 차례로 받는지 */
  slots: { key: string; lines: number }[];
}

/** 켜 둔 지표를 계산하는 코드. VM 이 계산할 지표가 없으면 null */
export function planOf(studies: readonly Study[]): StudyPlan | null {
  const rows: string[] = [];
  const slots: StudyPlan['slots'] = [];
  studies.forEach((study, i) => {
    const p = (key: string) => study.params[key] ?? STUDIES[study.kind].params.find((x) => x.key === key)!.initial;
    const own = (...plots: string[]) => rows.push(`    panel("p${i}") {`, ...plots.map((plot) => `        plot(${plot})`), '    }');
    switch (study.kind) {
      case 'sma':
      case 'bollinger':
        rows.push(`    plot(sma(close, ${p('length')}))`);
        break;
      case 'ema':
        rows.push(`    plot(ema(close, ${p('length')}))`);
        break;
      case 'volume':
        own(`sma(volume, ${p('length')})`);
        break;
      case 'rsi':
        own(`rsi(close, ${p('length')})`);
        break;
      case 'macd':
        rows.push(`    line${i} = ema(close, ${p('fast')}) - ema(close, ${p('slow')})`, `    signal${i} = ema(line${i}, ${p('signal')})`);
        own(`line${i}`, `signal${i}`, `line${i} - signal${i}`);
        break;
      case 'vwap':
        return;
    }
    slots.push({ key: studyKey(study), lines: VM_LINES[study.kind] });
  });
  return slots.length ? { source: ['on candle(1m) {', ...rows, '}', ''].join('\n'), slots } : null;
}
