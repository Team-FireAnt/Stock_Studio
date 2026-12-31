// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createStore, useStore } from "@/lib/store";
import type { CheckResult, Connection, Strategy } from "@/lib/types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const account = createStore<{ data: Partial<Connection> | undefined; error: unknown }>({ data: undefined, error: null });
const checkSource = vi.hoisted(() => vi.fn());
const turnOnTrade = vi.hoisted(() => vi.fn());
const turnOnChart = vi.hoisted(() => vi.fn());
vi.mock("@/vm/client", () => ({ checkSource }));
vi.mock("./account", () => ({ brokerName: () => "증권사", useAccount: () => ({ data: undefined }), useConnection: () => ({ ...useStore(account), reload: () => {} }) }));
vi.mock("./live", () => ({ turnOnTrade, turnOnChart, turnOffChart: () => {}, turnOffTrade: () => {}, useLive: () => ({ on: null }), useChartStrategy: () => null }));
vi.mock("@/lib/stocks", async (original) => ({ ...(await original<object>()), useStocks: () => new Map() }));

import { OnOff, StrategyAbout } from "./OnOff";
import { RunDialog } from "./RunDialog";

const strategy: Strategy = { id: 1, name: "돌파", source: "코드", created: 0, updated: 0 };
let root: Root;
let place: HTMLElement;
const draw = (node: React.ReactNode) => act(async () => root.render(<MemoryRouter>{node}</MemoryRouter>));
const buttonOf = (text: string) => [...document.querySelectorAll("button")].find((button) => button.textContent!.trim() === text)!;

beforeEach(() => {
  checkSource.mockReset().mockResolvedValue({ ok: true, kind: "trade", errors: [], leader: null } as unknown as CheckResult);
  turnOnTrade.mockReset().mockResolvedValue(true);
  turnOnChart.mockReset();
  account.set({ data: undefined, error: null });
  place = document.body.appendChild(document.createElement("div"));
  root = createRoot(place);
});
afterEach(async () => {
  await act(async () => root.unmount());
  place.remove();
});

describe("매매 전략 켜기 창", () => {
  const open = () => draw(<RunDialog strategy={strategy} codes={["990010"]} onClose={() => {}} />);

  it("어느 계좌로 주문이 나가는지 알기 전에는 모의라고 하지 않고 켜지도 않는다", async () => {
    await open();
    expect(document.body.textContent).not.toContain("모의");
    expect(buttonOf("켜기").disabled).toBe(true);
    await act(async () => account.set({ data: { kind: "mock" }, error: null }));
    expect(buttonOf("모의 계좌로 켜기").disabled).toBe(false);
    await act(async () => account.set({ data: { kind: "real" }, error: null }));
    expect(document.body.textContent).toContain("증권사 실제 계좌로 주문이 나가요.");
    await act(async () => buttonOf("실제 계좌로 켜기").click());
    expect(turnOnTrade).toHaveBeenCalledOnce();
  });

  it("계좌를 확인하지 못했으면 그렇다고 말한다", async () => {
    account.set({ data: undefined, error: new Error("끊김") });
    await open();
    expect(document.body.textContent).toContain("어느 계좌로 주문이 나가는지 확인하지 못했어요");
    expect(buttonOf("켜기").disabled).toBe(true);
  });

  it("검사하는 프로그램을 불러오지 못했으면 코드가 틀렸다고 하지 않는다", async () => {
    checkSource.mockRejectedValue(new Error("Alchemy VM 파일을 받지 못했어요."));
    account.set({ data: { kind: "mock" }, error: null });
    await open();
    expect(document.body.textContent).toContain("코드를 검사하지 못했어요. Alchemy VM 파일을 받지 못했어요.");
    expect(document.body.textContent).not.toContain("틀린 곳");
    expect(buttonOf("모의 계좌로 켜기").disabled).toBe(true);
  });
});

describe("전략의 켜고 끄는 단추", () => {
  const run = vi.fn();
  const open = () => draw(<><StrategyAbout source={strategy.source} /><OnOff strategy={strategy} onRun={run} /></>);
  beforeEach(() => {
    run.mockReset();
  });

  it("매매 전략은 창을 열고 차트 전략은 바로 켠다", async () => {
    await open();
    expect(place.textContent).toContain("매매 전략");
    await act(async () => buttonOf("꺼짐").click());
    expect(run).toHaveBeenCalledWith(strategy);
    checkSource.mockResolvedValue({ ok: true, kind: "chart", errors: [], leader: null });
    await draw(<OnOff key="chart" strategy={{ ...strategy, source: "차트" }} onRun={run} />);
    await act(async () => buttonOf("꺼짐").click());
    expect(turnOnChart).toHaveBeenCalledOnce();
    expect(run).toHaveBeenCalledOnce();
  });

  it("검사하지 못한 것과 틀린 것을 가른다", async () => {
    checkSource.mockRejectedValue(new Error("Alchemy VM 파일을 받지 못했어요."));
    await open();
    expect(place.textContent).toContain("검사하지 못했어요");
    expect(buttonOf("꺼짐").disabled).toBe(true);
    expect(buttonOf("꺼짐").title).toContain("받지 못했어요");
  });
});
