import { arrange, column, row, tabbed, type Rules, type Size } from './tree';
import type { Board } from './layout';

/** 시험에 쓰는 패널과 배치. 종목 화면의 것과 비슷하지만 화면이 바뀌어도 시험은 그대로이도록 따로 둔다 */
export const RULES: Rules = {
  chart: { label: '차트', min: [360, 260], first: [360, 500], fills: ['row', 'column'] },
  book: { label: '호가', min: [210, 200], first: [248, 500], fills: ['column'] },
  order: { label: '주문', min: [264, 300], first: [296, 500], fills: ['column'] },
  trades: { label: '체결', min: [210, 150], first: [280, 300] },
  talk: { label: '커뮤니티', min: [210, 150], first: [248, 300] },
  news: { label: '뉴스', min: [240, 150], first: [296, 300] },
  flow: { label: '체결강도', min: [240, 180], first: [280, 300] },
};
const withFirst = (sizes: Record<string, Size>): Rules =>
  Object.fromEntries(Object.entries(RULES).map(([name, rule]) => [name, { ...rule, first: sizes[name] ?? rule.first }]));

/** 창에 맞는 넓은 배치. 1152 = 592 + 248 + 296 + 틈 둘, 868 = 560 + 300 + 틈 하나 */
export const WIDE: Board = { rules: RULES, width: 1_152, room: 868 };
export const wide = arrange(column(row(column('chart', 'trades'), column('book', 'talk'), column('order', 'news'))), RULES);

/** 호가, 주문, 체결이 탭으로 한자리를 쓰는 배치 */
export const MID: Board = { rules: withFirst({ order: [340, 500] }), width: 913, room: 700 };
export const mid = arrange(column(row(column('chart', 'talk'), column(tabbed(['book', 'order', 'trades'], 'order'), 'news'))), MID.rules);

/** 창보다 길어서 내려 보는 배치 */
export const SMALL: Board = {
  rules: withFirst({
    chart: [360, 380], book: [390, 636], order: [390, 636], talk: [390, 340], news: [390, 340], trades: [390, 300], flow: [390, 300],
  }),
  width: 790,
  room: 680,
};
export const small = arrange(column('chart', row('book', 'order'), row('talk', 'news'), 'trades'), SMALL.rules);
