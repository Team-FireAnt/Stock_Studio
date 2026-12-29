/** 달력의 계산. 날은 "2026-12-29", 달은 "2026-12"로 적는다 */

const two = (n: number) => String(n).padStart(2, '0');

export const monthOf = (day: string) => day.slice(0, 7);

/** 달을 by 만큼 옮긴다 */
export function shiftMonth(month: string, by: number): string {
  const at = new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5)) - 1 + by, 1));
  return `${at.getUTCFullYear()}-${two(at.getUTCMonth() + 1)}`;
}

/** 그 달의 날을 일요일부터 한 주씩. 그 달이 아닌 칸은 null */
export function weeksOf(month: string): (string | null)[][] {
  const [year, index] = [Number(month.slice(0, 4)), Number(month.slice(5)) - 1];
  const blank = new Date(Date.UTC(year, index, 1)).getUTCDay();
  const length = new Date(Date.UTC(year, index + 1, 0)).getUTCDate();
  const cells: (string | null)[] = [
    ...Array<null>(blank).fill(null),
    ...Array.from({ length }, (_, i) => `${month}-${two(i + 1)}`),
  ];
  while (cells.length % 7) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, w) => cells.slice(w * 7, w * 7 + 7));
}
