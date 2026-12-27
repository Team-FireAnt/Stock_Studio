/** 작은 선 그래프의 좌표. 0 이 언제나 그림 안에 들어와서 기준선 위인지 아래인지 보인다 */
export function sparkPath(points: readonly number[], width: number, height: number): { line: string; zero: number } {
  const pad = 1.5; // 선 두께가 잘리지 않을 만큼
  const top = Math.max(0, ...points);
  const bottom = Math.min(0, ...points);
  const y = (v: number) => (top === bottom ? height / 2 : pad + ((top - v) / (top - bottom)) * (height - pad * 2));
  const gap = points.length > 1 ? (width - pad * 2) / (points.length - 1) : 0;
  const line = points.map((v, i) => `${i === 0 ? 'M' : 'L'}${(pad + i * gap).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  return { line, zero: y(0) };
}
