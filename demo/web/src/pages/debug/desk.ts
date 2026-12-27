import { column, defineDesk, row } from '../../ui';

/** 디버거의 패널과 배치. 넓으면 한 화면에 다 들어가고, 좁으면 화면을 내려 본다. 끌어서 크기를 바꾸기만 하고 자리는 옮기지 않는다 */
export const DEBUG = defineDesk(
  'debug',
  {
    charts: { label: '차트', min: [400, 340], first: [400, 420], fills: ['row', 'column'] },
    lights: { label: '조건별 결과', min: [280, 160], first: [340, 420], fills: ['column'] },
    book: { label: '호가', min: [200, 320], first: [248, 420], fills: ['column'] },
    ticks: { label: '체결', min: [210, 320], first: [292, 420], fills: ['column'] },
    more: { label: '자세히 보기', min: [280, 130], first: [896, 212] },
  },
  [
    { name: 'wide', from: 1304, first: column(row('charts', column(row('lights', 'book', 'ticks'), 'more'))) },
    {
      name: 'mid', from: 844,
      first: column(row('charts', 'lights'), row('book', 'ticks'), 'more'),
      sizes: { charts: [400, 600], lights: [340, 600], book: [310, 420], ticks: [620, 420], more: [896, 300] },
    },
    {
      name: 'small', from: 544,
      first: column('charts', 'lights', row('book', 'ticks'), 'more'),
      sizes: { charts: [400, 600], lights: [340, 400], book: [390, 420], ticks: [390, 420], more: [390, 300] },
    },
    {
      name: 'phone', from: 0,
      first: column('charts', 'lights', 'book', 'ticks', 'more'),
      flow: { charts: 600, lights: 'auto', book: 420, ticks: 380, more: 360 },
    },
  ],
);
