import { beforeEach, describe, expect, it, vi } from "vitest";
import type { NewsItem } from "@/lib/types";

const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get } }));

import { eventNotes, joinEvents, readAllEvents, readEvents, type EventPart } from "./together";

const DAY = 1_798_556_400; // 2026-12-30 0시
const item = (t: number, title = `기사 ${t}`): NewsItem => ({ t, title, link: `https://example.com/${title}` }) as NewsItem;
const part = (change: Partial<EventPart>): EventPart => ({ kind: "news", code: "990010", items: [], more: false, knownFrom: DAY - 86_400, failed: false, ...change });

describe("함께 있던 일을 읽기", () => {
  beforeEach(() => {
    get.mockReset();
  });

  it("한 번에 다 오지 않으면 이어서 읽고, 같은 때의 것이 쪽 사이에서 빠지거나 겹치지 않는다", async () => {
    const all = [item(500), item(400, "가"), item(400, "나"), item(300)];
    get.mockImplementation(async (_: string, { before, limit }: { before?: number; limit: number }) => {
      const rest = all.filter((one) => before === undefined || one.t < before);
      return { items: rest.slice(0, Math.min(limit, 2)), more: rest.length > 2, known_from: 1 };
    });
    const found = await readEvents("news", "990010", { from: 100, to: 600 }, 50);
    expect(found.items?.map((one) => one.title)).toEqual(["기사 500", "가", "나", "기사 300"]);
    expect(found.more).toBe(false);
  });

  it("정한 수에서 멈추고 더 있다고 알린다", async () => {
    get.mockResolvedValue({ items: [item(5), item(4)], more: true, known_from: 1 });
    expect(await readEvents("news", "990010", { from: 1 }, 2)).toMatchObject({ items: [{ t: 5 }, { t: 4 }], more: true });
    expect(get).toHaveBeenCalledOnce();
  });

  it("한쪽을 읽지 못해도 다른 쪽은 보여 준다", async () => {
    get.mockImplementation(async (path: string) => {
      if (path.endsWith("news")) throw new Error("끊김");
      return { items: [item(5, "공급계약")], more: false, known_from: 1 };
    });
    const parts = await readAllEvents(["990010"], { from: 1 }, 10);
    expect(joinEvents(parts)).toMatchObject([{ kind: "disclosures", title: "공급계약" }]);
    expect(eventNotes(parts, 1, "오늘", DAY)).toEqual(["뉴스를 읽지 못했어요."]);
  });
});

describe("없는 것과 모르는 것", () => {
  const news = part({});
  const disclosures = part({ kind: "disclosures" });

  it("둘 다 찾아봤는데 없으면 없다고 한다", () => {
    expect(eventNotes([news, disclosures], 0, "오늘", DAY)).toEqual(["오늘 나온 뉴스나 공시가 없어요."]);
    expect(eventNotes([news, disclosures], 3, "오늘", DAY)).toEqual([]);
  });
  it("한쪽을 받는 곳이 없으면, 찾아본 쪽만 없다고 한다", () => {
    expect(eventNotes([part({ items: null }), disclosures], 0, "오늘", DAY)).toEqual(["오늘 나온 공시는 없어요.", "뉴스는 받는 곳이 아직 없어서 알 수 없어요."]);
    expect(eventNotes([part({ items: null }), part({ kind: "disclosures", items: null })], 0, "오늘", DAY)).toEqual(["뉴스와 공시는 받는 곳이 아직 없어서 알 수 없어요."]);
  });
  it("읽지 못한 것을 없다고 하지 않는다", () => {
    expect(eventNotes([part({ failed: true }), part({ kind: "disclosures", failed: true })], 0, "오늘", DAY)).toEqual(["뉴스와 공시를 읽지 못했어요."]);
  });
  it("물어본 때보다 늦게 모으기 시작했으면 그때부터라고 알린다", () => {
    expect(eventNotes([part({ knownFrom: DAY }), disclosures], 2, "이때까지", DAY - 3600)).toEqual(["뉴스는 12-30부터 모은 것만 있어요."]);
  });
});
