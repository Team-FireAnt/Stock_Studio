type Row = [t: number, ticks: number, orderbooks: number];

/**
 * 1분마다 받은 양을 빈틈없이 만든다. t는 그 1분이 끝난 때다.
 * 아무것도 받지 못한 1분은 목록에 없다. 그대로 이으면 그 사이에도 받은 것처럼 비스듬한 선이 그려지므로 0건으로 채운다(08:50~09:00이 그렇다).
 * 아직 끝나지 않은 1분은 뺀다. 넣으면 받는 양이 갑자기 준 것처럼 보인다.
 */
export function everyMinute(rows: Row[], now: number): Row[] {
  const full: Row[] = [];
  for (const row of rows) {
    if (row[0] > now) break;
    const before = full.at(-1);
    if (before) for (let t = before[0] + 60; t < row[0]; t += 60) full.push([t, 0, 0]);
    full.push(row);
  }
  return full;
}
