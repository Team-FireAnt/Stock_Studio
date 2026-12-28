import { column, defineDesk, row, tabbed } from '../../ui';

/**
 * 차트·주문 탭의 패널과 처음 배치. 커뮤니티는 호가 아래, 뉴스·공시는 주문 아래에 둔다.
 * 처음 크기의 높이 536 은 상한가와 하한가, 그리고 그 사이의 호가 스무 줄이 다 들어가는 높이다. 노트북에서도 아랫줄의 제목이 보여서 아래에 더 있는 것을 알 수 있다.
 * 가격대별 거래량과 체결강도는 처음에는 나와 있지 않고, 패널 편집에서 더한다.
 */
export const TRADE = defineDesk(
  'trade',
  {
    chart: { label: '차트', min: [360, 260], first: [360, 536], fills: ['row', 'column'] },
    book: { label: '호가', min: [210, 200], first: [248, 536], fills: ['column'] },
    order: { label: '주문', min: [264, 300], first: [296, 536], fills: ['column'] },
    trades: { label: '체결', min: [230, 150], first: [280, 300] },
    talk: { label: '커뮤니티', min: [210, 150], first: [248, 300] },
    news: { label: '뉴스·공시', min: [240, 150], first: [296, 300] },
    prices: { label: '가격대별 거래량', min: [240, 150], first: [280, 300] },
    strength: { label: '체결강도', min: [240, 180], first: [280, 300] },
  },
  [
    {
      name: 'wide', from: 1024,
      first: column(row(column('chart', 'trades'), column('book', 'talk'), column('order', 'news'))),
    },
    // 차트 옆에는 호가, 주문, 체결 가운데 고른 것 하나만 둔다
    {
      name: 'mid', from: 884,
      first: column(row(column('chart', 'talk'), column(tabbed(['book', 'order', 'trades'], 'order'), 'news'))),
      sizes: { order: [340, 536] },
    },
    // 여기서부터는 창보다 길어서 화면을 내려 본다. 크기는 두 칸으로 나눈 화면에 맞춘다
    {
      name: 'small', from: 544,
      first: column('chart', row('book', 'order'), row('talk', 'news'), 'trades'),
      sizes: {
        chart: [360, 380], book: [390, 636], order: [390, 636], talk: [390, 340], news: [390, 340],
        trades: [390, 300], prices: [390, 300], strength: [390, 300],
      },
    },
    // 휴대전화. 위에서부터 차례로 펼친다. 호가창은 안에서 스크롤하므로, 손가락으로 화면을 내릴 자리가 남게 낮게 둔다
    {
      name: 'phone', from: 0,
      first: column('chart', tabbed(['book', 'order', 'trades'], 'order'), 'talk', 'news'),
      flow: {
        chart: 400, book: 560, order: 'auto', trades: 460, talk: 400, news: 360, prices: 'auto', strength: 300,
      },
    },
  ],
);
