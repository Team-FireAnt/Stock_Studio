import { describe, expect, it } from "vitest";
import { clampView, clusterDots, spreadDots, emptySpan, include, indexAt, niceTicks, padSpan, timeLabels, valueAt, visibleRange, xOf, yOf, zoomAt } from "./scale";

const KST_0900 = Date.parse("2026-12-30T00:00:00Z") / 1000; // 한국 시각 09:00

describe("가로축", () => {
  it("번호와 좌표가 서로 거꾸로 돌아온다", () => {
    const view = { barWidth: 7.3, offset: -12.4 };
    for (const index of [0, 17, 299]) expect(indexAt(view, 300, 800, xOf(view, 300, 800, index))).toBeCloseTo(index, 9);
  });

  it("앞에 옛 봉을 붙여도 보던 봉이 같은 자리에 있다", () => {
    const view = { barWidth: 6, offset: -20 };
    expect(xOf(view, 300, 800, 250)).toBe(xOf(view, 900, 800, 850));
  });

  it("마우스가 가리키던 봉을 그 자리에 둔 채 확대한다", () => {
    const view = { barWidth: 6, offset: -40 };
    const before = indexAt(view, 600, 800, 333);
    const zoomed = zoomAt(view, 600, 800, 333, 1.7, false);
    expect(zoomed.barWidth).toBeCloseTo(10.2);
    expect(indexAt(zoomed, 600, 800, 333)).toBeCloseTo(before, 9);
  });

  it("봉 하나는 48px보다 커지지 않는다", () => {
    expect(zoomAt({ barWidth: 40, offset: 0 }, 600, 800, 700, 10, false).barWidth).toBe(48);
  });

  it("기간이 정해진 차트는 기간 전체보다 축소되지 않고 밖으로 밀리지 않는다", () => {
    const view = clampView({ barWidth: 0.0001, offset: 50 }, 1000, 800, true);
    expect(view).toEqual({ barWidth: 0.8, offset: 0 });
    const panned = clampView({ barWidth: 8, offset: -5000 }, 1000, 800, true);
    expect(indexAt(panned, 1000, 800, 0)).toBeCloseTo(-0.5);
  });

  it("보이는 봉의 범위를 준다", () => {
    expect(visibleRange({ barWidth: 10, offset: 0 }, 100, 100)).toEqual([90, 100]);
    expect(visibleRange({ barWidth: 10, offset: 2 }, 100, 100)).toEqual([92, 100]);
    expect(visibleRange({ barWidth: 10, offset: 0 }, 3, 100)).toEqual([0, 3]);
  });
});

describe("세로축", () => {
  it("값이 없는 자리는 범위에 넣지 않는다", () => {
    const span = emptySpan();
    for (const value of [NaN, 5, 9, NaN, 7]) include(span, value);
    expect(span).toEqual({ min: 5, max: 9 });
  });

  it("맨 위와 맨 아래의 값이 칸의 끝에 붙지 않는다", () => {
    const span = padSpan({ min: 100, max: 200 }, 0.1, 0.1);
    expect(yOf(span, 0, 300, 200)).toBeGreaterThan(0);
    expect(yOf(span, 0, 300, 100)).toBeLessThan(300);
    expect(valueAt(span, 0, 300, yOf(span, 0, 300, 137))).toBeCloseTo(137, 9);
  });

  it("값이 하나뿐이어도 범위가 0이 되지 않는다", () => {
    const span = padSpan({ min: 71000, max: 71000 }, 0.1, 0.1);
    expect(span.max).toBeGreaterThan(span.min);
  });

  it("축에는 어림수를 적는다", () => {
    expect(niceTicks({ min: 70_120, max: 71_480 }, 300)).toEqual([70_200, 70_400, 70_600, 70_800, 71_000, 71_200, 71_400]);
  });
});

describe("시간축의 글자", () => {
  it("날이 바뀌는 곳을 먼저 적고 겹치지 않게 둔다", () => {
    const times = new Float64Array([
      ...Array.from({ length: 60 }, (_, index) => KST_0900 - 86_400 + (index + 1) * 60),
      ...Array.from({ length: 60 }, (_, index) => KST_0900 + (index + 1) * 60),
    ]);
    const labels = timeLabels(times, "1m", 0, times.length, (index) => index * 8, 60);
    expect(labels.find((label) => label.strong)).toEqual({ index: 60, text: "12-30", strong: true });
    const xs = labels.map((label) => label.index * 8);
    for (let index = 1; index < xs.length; index += 1) expect(xs[index] - xs[index - 1]).toBeGreaterThanOrEqual(60);
    expect(labels.some((label) => label.text === "09:30")).toBe(true);
  });

  it("일봉은 달과 해를 적는다", () => {
    const start = Date.parse("2026-11-20T11:00:00Z") / 1000;
    const times = new Float64Array(Array.from({ length: 60 }, (_, index) => start + index * 86_400));
    const labels = timeLabels(times, "1d", 0, times.length, (index) => index * 10, 60);
    expect(labels.map((label) => label.text)).toContain("12월");
    expect(labels.find((label) => label.strong)?.text).toBe("2027년");
  });
});

describe("겹친 점", () => {
  const dot = (x: number, y = 0) => ({ x, y });
  it("70% 이상 겹치면 하나로 모은다", () => {
    // 지름 10에서 3만큼 떨어지면 7이 겹친다.
    expect(clusterDots([dot(0), dot(3)], 5)).toHaveLength(1);
    expect(clusterDots([dot(0), dot(3.1)], 5)).toHaveLength(2);
  });
  it("모인 점을 세로로 펼치고, 칸을 벗어나지 않게 옮긴다", () => {
    const bounds = { left: 0, right: 200, top: 0, bottom: 100 };
    expect(spreadDots(3, 100, 50, 16, bounds)).toEqual([{ x: 100, y: 34 }, { x: 100, y: 50 }, { x: 100, y: 66 }]);
    expect(spreadDots(3, 100, 2, 16, bounds)!.map((spot) => spot.y)).toEqual([8, 24, 40]);
  });
  it("한 줄에 다 서지 못하면 옆으로 줄을 더 세우고, 그래도 못 서면 펼치지 않는다", () => {
    const bounds = { left: 0, right: 200, top: 0, bottom: 100 };
    const spots = spreadDots(8, 100, 50, 16, bounds)!;
    expect(new Set(spots.map((spot) => spot.x)).size).toBe(2);
    expect(spots.every((spot) => spot.y >= 8 && spot.y <= 92)).toBe(true);
    expect(spreadDots(500, 100, 50, 16, bounds)).toBeNull();
  });
  it("가로가 가까워도 높이가 멀면 따로 둔다", () => {
    expect(clusterDots([dot(0, 0), dot(1, 40), dot(2, 1)], 5).map((cluster) => cluster.items.length)).toEqual([2, 1]);
  });
});
