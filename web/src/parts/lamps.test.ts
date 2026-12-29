import { expect, it } from 'vitest';
import { shortNote, whyOff } from './lamps';


it('비어 있거나 틀린 코드는 켤 수 없고 까닭을 말한다. 쓰지 않은 코드는 틀린 코드가 아니다', () => {
  const empty = 'strategy "새 전략"\n\non bar_close(1m) {\n\n}\n';
  expect(whyOff({ source: empty, ok: true, errors: 0 })).toBe('아직 비어 있어요');
  expect(whyOff({ source: empty.replace('\n\n}', ' plot(clse) }'), ok: false, errors: 2 })).toBe('고칠 곳 2곳');
  expect(whyOff({ source: empty.replace('\n\n}', ' plot(close) }'), ok: true, errors: 0 })).toBeNull();
});

it('상태의 첫 문장만 줄에 적는다', () => {
  const note = (status_note: string) => shortNote({ status_note });
  expect(note('오늘 손실이 한도에 닿아서 새로 사지 않아요. 갖고 있는 종목의 익절·손절은 계속 지켜요. 다음 거래일에 풀려요.'))
    .toBe('오늘 손실이 한도에 닿아서 새로 사지 않아요');
  expect(note('장이 열리는 12월 28일 09:00부터 판단해요.')).toBe('장이 열리는 12월 28일 09:00부터 판단해요');
  expect(note('')).toBeNull();
});
