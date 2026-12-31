import type { Reason } from '../../api/types';

/** 함께 있던 일을 누르면 갈 곳. 테마처럼 열어 볼 글이 없으면 null */
export function whereTo({ source, link }: Reason, symbol: string): { href: string; outside: boolean } | null {
  if (source === 'theme') return null;
  if (/^https?:\/\//.test(link)) return { href: link, outside: true };
  return { href: `/stock/${symbol}/news`, outside: false };
}
