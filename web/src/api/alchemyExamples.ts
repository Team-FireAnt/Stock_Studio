import type { StrategyExample } from './types';

/**
 * 언어 팀이 저장소의 alchemy/examples 에 써 둔 전략(.alc)을 예제로 읽는다. 빌드할 때 글자 그대로 묶인다.
 * 시험의 정답을 맞춰 보는 expected 폴더는 뺀다. 문법을 보여 주는 예제이고 추천하는 매매가 아니다.
 */
const sources = import.meta.glob<string>(['../../../alchemy/examples/**/*.alc', '!**/expected/**'], {
  query: '?raw', import: 'default', eager: true,
});

/** 화면에 보여 줄 이름과 설명. 처음 쓰는 사람에게 권하는 것이 먼저다. 여기에 없는 파일은 파일 이름으로 뒤에 붙는다 */
const KNOWN: Record<string, Pick<StrategyExample, 'name' | 'about'>> = {
  'first_signal': { name: '평균을 넘으면 알림', about: '종가가 앞 3봉의 평균보다 높으면 알려요' },
  'composition/chart': { name: '평균선 그리기', about: '3봉 평균을 차트에 그려요' },
  'chart': { name: '이동평균과 RSI 차트', about: '12봉과 26봉 지수이동평균, RSI를 그리고 골든크로스에 표시해요' },
  'chart_position': { name: '기준선이 있는 차트', about: '이동평균과 RSI에 기준선을 더해요' },
  'composition/alert': { name: '최고가 돌파 알림', about: '종가가 앞 3봉의 최고가를 넘으면 알려요' },
  'stop_loss': { name: '손절이 있는 매수', about: '종가가 앞 3봉의 평균을 넘으면 10주 사고, 3% 내리면 팔아요' },
  'composition/trade': { name: '평균선 매매', about: '평균 위에서 5주 사고, 아래에서 2주 팔아요' },
  'composition/half_sell': { name: '절반씩 팔기', about: '평균 위에서 5주 사고, 아래로 내려가면 가진 주식의 절반을 팔아요' },
  'composition/volume_trend': { name: '거래량이 붙은 상승', about: '거래량이 평소의 1.5배이고 오른 봉에서 5주 사요' },
  'supplier/supplier': { name: '기준 종목의 공급사', about: '기준 종목이 전날보다 3% 이상 오르는 순간, 그 공급사이면 10주 사요' },
  'supplier/customer': { name: '기준 종목의 고객사', about: '기준 종목이 3% 이상 올랐고 그 고객사이면 2주 사요' },
};

/** "../../../alchemy/examples/supplier/supplier.alc" → "supplier/supplier" */
const keyOf = (path: string) => path.replace(/^.*\/examples\//, '').replace(/\.alc$/, '');

export function examplesFrom(files: Record<string, string>): StrategyExample[] {
  const found = new Map(Object.entries(files).map(([path, source]) => [keyOf(path), source]));
  const known = Object.keys(KNOWN).filter((key) => found.has(key));
  const others = [...found.keys()].filter((key) => !(key in KNOWN)).sort();
  return [...known, ...others].map((key) => ({ ...(KNOWN[key] ?? { name: key, about: '' }), source: found.get(key)! }));
}

export const alchemyExamples: StrategyExample[] = examplesFrom(sources);
