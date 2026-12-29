import { fetchBookAt } from '../../api/orderbook';
import { fetchRelations } from '../../api/relations';
import type { Book, Epoch, Graph } from '../../api/types';
import { isRegular } from '../../chart/time';
import { graphOf } from '../../state/relations';
import { bookOf } from '../stock/useBook';

/** 멈춘 봉이 닫힌 때의 것을 시세 서버에 묻는다. 서버가 그때의 것으로 주는 것은 호가(/orderbook)와 공급 관계(/relations)뿐이다 */

export interface BookThen {
  /** 물은 시각 */
  at: Epoch;
  /** 그날 그 시각까지 받은 호가가 없으면 null */
  book: Book | null;
}

/** at 과 같거나 그보다 앞선, 그날의 마지막 호가. 서버가 어느 장의 호가인지 주지 않아서 호가의 시각으로 가른다 */
export async function bookThen(symbol: string, at: Epoch, signal?: AbortSignal): Promise<BookThen> {
  const book = await fetchBookAt(symbol, at, signal);
  if (!book) return { at, book: null };
  const made = bookOf(symbol, book, null);
  return { at, book: { ...made, session: isRegular(made.t) ? 'regular' : sessionOf(made.t) } };
}

/** 정규장 밖의 시각이 장 시작 전인지 마감 뒤인지. 한국 시각 12시를 기준으로 가른다 */
const sessionOf = (t: Epoch): Book['session'] => ((t + 9 * 3_600) % 86_400 < 12 * 3_600 ? 'pre' : 'after');

/** at 에 이미 알려져 있던 공급 관계 */
export const graphThen = async (symbol: string, at: Epoch, signal?: AbortSignal): Promise<Graph> =>
  graphOf(await fetchRelations(symbol, at, signal), at);
