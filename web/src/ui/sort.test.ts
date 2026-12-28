import { expect, it } from 'vitest';
import { sortBy } from './sort';

const rows = [
  { name: '하나', price: 300 },
  { name: '카카오', price: null },
  { name: 'NAVER', price: 100 },
  { name: '삼성전자', price: 300 },
];
const names = (list: typeof rows) => list.map((r) => r.name);

it('모르는 값은 어느 방향이든 맨 뒤이고, 같은 값은 원래 순서를 지킨다', () => {
  expect(names(sortBy(rows, (r) => r.price, 'desc'))).toEqual(['하나', '삼성전자', 'NAVER', '카카오']);
  expect(names(sortBy(rows, (r) => r.price, 'asc'))).toEqual(['NAVER', '하나', '삼성전자', '카카오']);
});
it('글자는 가나다순이고 원래 배열은 건드리지 않는다', () => {
  const before = names(rows);
  expect(names(sortBy(rows, (r) => r.name, 'asc'))).toEqual(['삼성전자', '카카오', '하나', 'NAVER']);
  expect(names(rows)).toEqual(before);
});
