import { LinkTabs } from '../../ui';

/** 백테스트 화면의 두 갈래. 둘 다 지난 시세로 전략을 돌리고, 결과를 한 번에 볼지 하루를 따라가며 볼지가 다르다 */
export const BacktestTabs = ({ replay = false }: { replay?: boolean }) => (
  <LinkTabs
    label="백테스트"
    tabs={[
      { to: '/backtests', label: '백테스트', end: replay }, // 재생의 주소도 /backtests 로 시작한다
      { to: '/backtests/replay', label: '하루 재생' },
    ]}
  />
);
