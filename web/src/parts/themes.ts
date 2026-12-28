import type { Theme } from '../api/types';

/** 테마의 종목 가운데 몇이 올랐는지. 시세를 모으지 않는 종목뿐이거나 첫날의 장이 열리기 전이면 셀 종목이 없다 */
export const risenIn = ({ up, total }: Pick<Theme, 'up' | 'total'>): string =>
  total ? `시세가 있는 ${total}종목 가운데 ${up}종목이 올랐어요.` : '등락률을 아는 종목이 없어요.';
