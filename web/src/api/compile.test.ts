import { afterEach, expect, it, vi } from 'vitest';
import { compileSource, trades, usesLeader } from './compile';

vi.mock('./vm', () => import('./testVm'));

afterEach(() => vi.unstubAllGlobals());

/** 주소마다 정해 둔 답을 주는 가짜 시세 서버 */
function server(answers: Record<string, unknown>) {
  const asked: { url: string; body: unknown }[] = [];
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    asked.push({ url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const found = Object.entries(answers).find(([path]) => url.includes(path));
    return new Response(JSON.stringify(found?.[1] ?? {}), { status: found ? 200 : 404 });
  });
  return asked;
}

it('코드를 브라우저의 VM 으로 검사하고, 틀린 곳을 편집기의 모양으로 바꾼다', async () => {
  const source = 'on candle(1m) {\n    x = \n}';
  const asked = server({ '/stocks': { stocks: [{ code: '000660', name: 'SK하이닉스', market: 'KOSPI' }] } });
  const out = await compileSource(source, '000660');
  expect(asked.some((a) => a.url.includes('/strategy/check'))).toBe(false);
  expect(out).toMatchObject({ ok: false, interval: 1, cards: [], checks: [{ id: 'syntax', ok: false }] });
  expect(out.diagnostics).toMatchObject([{ check: 'syntax', span: { line: 2 } }]);
  expect(out.diagnostics[0]!.message).not.toBe('');
  expect(out.symbols).toEqual([{ symbol: '000660', name: 'SK하이닉스', market: 'KOSPI', role: 'watch' }]);
});

it('통과한 코드는 봉의 길이와, 사고파는 코드인지를 알려 준다', async () => {
  server({ '/stocks': { stocks: [] } });
  const out = await compileSource('guard { stop_loss = 3% }\non candle(5m) { if close > open { buy(1주) } }', '000660');
  expect(out).toMatchObject({ ok: true, interval: 5, diagnostics: [], checks: [{ ok: true }] });
  expect(out.symbols[0]!.role).toBe('trade');
});

it('주석과 글자 안의 낱말은 세지 않는다', () => {
  expect(trades('if a { buy(10주) }')).toBe(true);
  expect(trades('// buy(10주)\nmarker(a, "sell(1주)")')).toBe(false);
  expect(usesLeader('x = leader.close')).toBe(true);
  expect(usesLeader('leader_like = 1 // leader.close')).toBe(false);
});
