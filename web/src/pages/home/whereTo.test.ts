import { expect, it } from 'vitest';
import type { Reason } from '../../api/types';
import { whereTo } from './whereTo';

const to = (source: Reason['source'], link: string) => whereTo({ source, link } as Reason, '042700');

it('원문이 있으면 새 창으로, 없으면 종목의 뉴스 목록으로 간다', () => {
  expect(to('news', 'https://news.kr/1')).toEqual({ href: 'https://news.kr/1', outside: true });
  expect(to('disclosure', '')).toEqual({ href: '/stock/042700/news', outside: false });
});
it('테마에는 열어 볼 글이 없고, 웹 주소가 아닌 것은 열지 않는다', () => {
  expect(to('theme', '')).toBeNull();
  expect(to('news', 'javascript:alert(1)')?.outside).toBe(false);
});
