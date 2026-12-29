import { expect, it } from 'vitest';
import { inTurn } from './inTurn';

/** 부를 때마다 끝내는 함수를 하나씩 쌓는 일 */
function manual() {
  const ends: (() => void)[] = [];
  return { ends, go: inTurn(() => new Promise<void>((ok) => ends.push(ok))) };
}
const settle = () => new Promise((ok) => setTimeout(ok));

it('하는 중에 여러 번 불러도 한 번만 더 한다', async () => {
  const { ends, go } = manual();
  void go();
  void go();
  void go();
  expect(ends).toHaveLength(1);
  ends[0]!();
  await settle();
  expect(ends).toHaveLength(2);
  ends[1]!();
  await settle();
  expect(ends).toHaveLength(2);
});

it('부르기 전에 시작한 일이 끝난 것으로는 끝나지 않는다', async () => {
  const { ends, go } = manual();
  let done = false;
  void go();
  void go().then(() => (done = true));
  ends[0]!();
  await settle();
  expect(done).toBe(false);
  ends[1]!();
  await settle();
  expect(done).toBe(true);
});
