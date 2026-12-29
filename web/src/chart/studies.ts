import type { Timeframe } from '../api/types';
import { num, short } from '../format';
import { column, VOLUME, type Bars } from './bars';
import * as maths from './maths';
import type { Range } from './scale';

/** 전략 코드의 color= 과 같은 이름. tokens.css 의 --c-… 로 칠한다. */
export type ColorName = 'red' | 'blue' | 'green' | 'orange' | 'yellow' | 'purple' | 'pink' | 'teal' | 'gray';
/** 전략 코드가 직접 정한 색. 언어는 색을 #RRGGBB 로 내보낸다(alchemy/spec/language.md) */
export type HexColor = `#${string}`;
/** 그릴 색. 이름이면 화면의 밝기에 맞는 값을 쓰고, #RRGGBB 면 적힌 그대로 그린다 */
export type Color = ColorName | HexColor;
export const isHex = (color: string): color is HexColor => /^#[0-9a-f]{6}$/i.test(color);
/** 캔버스에 칠할 색. 이름은 지금 화면의 값으로 바꾸고, #RRGGBB 는 그대로 쓴다 */
export const inkOf = (theme: { colors: Record<ColorName, string> }, color: Color) => (isHex(color) ? color : theme.colors[color]);
/** HTML 에 칠할 색 */
export const cssColor = (color: Color) => (isHex(color) ? color : `var(--c-${color})`);

/** 새 선에 차례로 주는 색. 빨강과 파랑은 오름과 내림에만 쓰므로 없고, 앞의 셋은 색을 구별하기 어려운 사람도 나눠 볼 수 있다. */
export const LINE_COLORS: ColorName[] = ['orange', 'purple', 'teal', 'pink', 'yellow', 'green', 'gray'];

// ---- 그릴 것의 모양 -------------------------------------------------------------

export interface Line {
  /** 한 칸에 선이 여럿일 때 구별하는 이름. "상단", "신호" */
  name: string;
  color: Color;
  /** line 선, thin 가는 선, dash 점선, bars 0 에서 자라는 막대, volume 봉의 방향으로 칠하는 막대 */
  look: 'line' | 'thin' | 'dash' | 'bars' | 'volume';
  /** 봉마다 하나. NaN 은 값없음 */
  values: Float64Array;
  /** 날마다 새로 시작하는 선. 날짜가 바뀌는 자리에서 끊는다 */
  daily?: boolean;
}
/** 범례의 한 칸. 볼린저밴드처럼 선이 여럿인 지표도 하나다. */
export interface Layer {
  id: string;
  label: string;
  lines: Line[];
  /** 첫 선과 마지막 선 사이를 옅게 칠한다 */
  filled?: boolean;
  text: (v: number) => string;
}
/** 위아래로 나눈 그림의 한 칸 */
export interface Pane {
  id: string;
  /** 이 칸에 담는 값의 단위. 단위가 같은 것끼리만 한 칸에 그린다 */
  unit: string;
  layers: Layer[];
  /** 위아래가 정해진 칸. RSI 는 0~100 */
  fixed?: Range;
  /** 0 을 바닥에 두는 칸(거래량) */
  fromZero?: boolean;
  /** 가로 기준선. RSI 30·70 */
  guides: number[];
  axis: (v: number) => string;
}

/** 가격이 아닌 숫자. 크기에 맞춰 소수 자릿수를 정한다. */
export const decimal = (v: number) => {
  const digits = Math.abs(v) >= 100 ? 0 : Math.abs(v) >= 10 ? 1 : 2;
  const rounded = Number(v.toFixed(digits));
  if (rounded === 0) return '0'; // "−0.00" 이 되지 않게
  return rounded.toLocaleString('ko-KR', { minimumFractionDigits: digits }).replace('-', '−');
};

// ---- 지표 목록 -----------------------------------------------------------------

export type StudyKind = 'sma' | 'ema' | 'bollinger' | 'vwap' | 'volume' | 'rsi' | 'macd';

export interface Study {
  /** 이동평균처럼 같은 지표를 여러 개 켤 수 있어서 종류와 따로 둔다 */
  id: string;
  kind: StudyKind;
  params: Record<string, number>;
  color: ColorName;
}

export interface StudyParam {
  key: string;
  label: string;
  initial: number;
  min: number;
  max: number;
  step?: number;
}

export interface StudyInfo {
  label: string;
  /** 지표를 고를 때 보여 주는 한 줄 설명 */
  about: string;
  /** 봉 위에 겹쳐 그리는지, 아래에 칸을 따로 두는지 */
  place: 'price' | 'own';
  params: StudyParam[];
  /** 여러 개를 함께 켤 수 있는지 */
  many: boolean;
  color?: ColorName;
}

const length = (initial: number, label = '봉 수') => ({ key: 'length', label, initial, min: 2, max: 400 });

export const STUDIES: Record<StudyKind, StudyInfo> = {
  sma: { label: '이동평균', about: '최근 몇 봉의 종가를 평균한 선', place: 'price', params: [length(20)], many: true },
  ema: { label: '지수이동평균', about: '최근 값에 더 무게를 둔 평균선', place: 'price', params: [length(20)], many: true },
  bollinger: {
    label: '볼린저밴드', about: '평균선 위아래로 가격이 흔들리는 폭', place: 'price', many: false, color: 'gray',
    params: [length(20), { key: 'width', label: '폭(표준편차)', initial: 2, min: 0.5, max: 5, step: 0.5 }],
  },
  vwap: { label: 'VWAP', about: '그날 거래된 가격을 거래량으로 평균한 선', place: 'price', params: [], many: false, color: 'pink' },
  volume: { label: '거래량', about: '봉마다 거래된 주식 수와 그 평균', place: 'own', params: [length(20, '평균 봉 수')], many: false, color: 'orange' },
  rsi: { label: 'RSI', about: '오른 폭과 내린 폭의 비율. 70을 넘으면 많이 오른 편', place: 'own', params: [length(14)], many: false, color: 'purple' },
  macd: {
    label: 'MACD', about: '짧은 평균과 긴 평균의 차이', place: 'own', many: false, color: 'teal',
    params: [
      { ...length(12, '짧은 평균'), key: 'fast' },
      { ...length(26, '긴 평균'), key: 'slow' },
      { ...length(9, '신호 평균'), key: 'signal' },
    ],
  },
};

let made = 0;
/** 지표 하나를 만든다. 색을 정하지 않으면 used 에 없는 색을 차례로 준다. */
export function newStudy(kind: StudyKind, params: Record<string, number> = {}, color?: ColorName, used: Study[] = []): Study {
  const info = STUDIES[kind];
  const free = LINE_COLORS.find((c) => !used.some((s) => s.color === c)) ?? LINE_COLORS[0]!;
  return {
    id: `${kind}-${Date.now().toString(36)}-${made++}`,
    kind,
    params: Object.fromEntries(info.params.map((p) => [p.key, params[p.key] ?? p.initial])),
    color: color ?? info.color ?? free,
  };
}

/** 처음 켜져 있는 지표: 이동평균 5·20·60 과 거래량 */
export const defaultStudies = (): Study[] => [
  newStudy('sma', { length: 5 }, 'orange'), newStudy('sma', { length: 20 }, 'purple'), newStudy('sma', { length: 60 }, 'teal'), newStudy('volume'),
];

/** "이동평균 20", "MACD 12 26 9" */
export const studyLabel = (s: Study) => [STUDIES[s.kind].label, ...STUDIES[s.kind].params.map((p) => s.params[p.key])].join(' ');

// ---- 계산 --------------------------------------------------------------------

export interface StudyData {
  bars: Bars;
  closes: Float64Array;
  /** 날마다 첫 봉의 번호 */
  days: readonly number[];
  tf: Timeframe;
}

/**
 * 지수평균은 읽어 온 첫 봉들의 평균에서 시작한다. 그래서 봉을 얼마나 읽었는지에 따라 같은 봉의 값이 달라진다.
 * 새 봉마다 그 차이는 (1 - 무게)배로 준다. 이만큼(무게의 역수의 배) 지나면 십만 분의 1이 되어 호가 하나보다 훨씬 작다.
 */
const SETTLED = Math.log(1e5);

/** 값이 정해지기까지 앞에 있어야 하는 봉 수. 차트는 화면의 첫 봉보다 이만큼 앞까지 읽는다. */
export function warmup({ kind, params }: Study): number {
  const p = (key: string) => params[key] ?? STUDIES[kind].params.find((x) => x.key === key)!.initial;
  const average = (n: number) => n + Math.ceil((SETTLED * (n + 1)) / 2);
  switch (kind) {
    case 'ema':
      return average(p('length'));
    case 'macd':
      return average(Math.max(p('fast'), p('slow'))) + average(p('signal'));
    case 'rsi':
      return p('length') + Math.ceil(SETTLED * p('length')); // Wilder 방식은 새 값의 무게가 1/n 이다
    case 'vwap':
      return 0; // 날마다 새로 시작하고, 앞이 잘린 날은 그리지 않는다
    default:
      return p('length');
  }
}

/**
 * 지표 하나를 그릴 수 있는 모양으로 만든다. pane 이 없으면 봉 위에 겹쳐 그린다.
 * vm 은 브라우저의 VM 이 계산한 선들이다(studyCode.ts, #139). 주면 그것을 그리고, 주지 않으면 여기서 계산한다.
 * 볼린저밴드의 폭(표준편차)과 VWAP 은 VM 에 그 계산이 없어서 언제나 여기서 계산한다.
 */
export function computeStudy(study: Study, { bars, closes, days, tf }: StudyData, vm?: readonly Float64Array[]): { layer: Layer; pane?: Omit<Pane, 'layers'> } {
  const { kind, color, id } = study;
  const p = (key: string) => study.params[key] ?? STUDIES[kind].params.find((x) => x.key === key)!.initial;
  const line = (values: Float64Array, name = '', look: Line['look'] = 'line', c: Color = color): Line => ({ name, values, look, color: c });
  const layer = (lines: Line[], text: Layer['text'], filled = false): Layer => ({ id, label: studyLabel(study), lines, text, filled });

  switch (kind) {
    case 'sma':
      return { layer: layer([line(vm?.[0] ?? maths.sma(closes, p('length')))], num) };
    case 'ema':
      return { layer: layer([line(vm?.[0] ?? maths.ema(closes, p('length')))], num) };
    case 'vwap':
      return { layer: layer([{ ...line(maths.vwap(bars, days, tf)), daily: true }], num) };
    case 'bollinger': {
      const band = maths.bollinger(closes, p('length'), p('width'), vm?.[0]);
      return { layer: layer([line(band.upper, '상단', 'thin'), line(band.middle, '가운데', 'thin'), line(band.lower, '하단', 'thin')], num, true) };
    }
    case 'volume': {
      const volume = column(bars, VOLUME);
      return {
        layer: { ...layer([line(volume, '', 'volume'), line(vm?.[0] ?? maths.sma(volume, p('length')), '평균')], num), label: STUDIES.volume.label },
        pane: { id, unit: 'quantity', fromZero: true, guides: [], axis: short },
      };
    }
    case 'rsi':
      return {
        layer: layer([line(vm?.[0] ?? maths.rsi(closes, p('length')))], (v) => v.toFixed(1)),
        pane: { id, unit: 'rsi', fixed: { min: 0, max: 100 }, guides: [30, 70], axis: (v) => v.toFixed(0) },
      };
    case 'macd': {
      const m = vm?.length === 3 ? { line: vm[0]!, signal: vm[1]!, gap: vm[2]! } : maths.macd(closes, p('fast'), p('slow'), p('signal'));
      return {
        layer: layer([line(m.gap, '차이', 'bars', 'gray'), line(m.line, 'MACD'), line(m.signal, '신호', 'dash', 'orange')], decimal),
        pane: { id, unit: 'macd', guides: [0], axis: decimal },
      };
    }
  }
}
