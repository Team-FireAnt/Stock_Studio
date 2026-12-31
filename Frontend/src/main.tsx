import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { api } from "./lib/api";
import { marketState, syncClock } from "./lib/clock";
import { marketSocket, mergeIndices } from "./lib/market-socket";
import type { IndexValue, MarketState } from "./lib/types";
import { loadUser } from "./lib/user";
import { startUserSocket } from "./lib/user-socket";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/shell.css";
import "./styles/chart.css";

async function readMarket(): Promise<void> {
  try {
    const [state, answer] = await Promise.all([
      api.get<MarketState>("/api/market/state"),
      api.get<{ indices: IndexValue[] }>("/api/indices"),
    ]);
    syncClock(state.t);
    marketState.set(state);
    marketSocket.indices.set((now) => mergeIndices(now, answer.indices));
  } catch {
    // 웹소켓이 이어지면 같은 값이 온다. 끊긴 것은 화면의 띠가 알린다.
  }
}

void readMarket();
void loadUser();
marketSocket.start();
startUserSocket();
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") marketSocket.reconnectNow();
});

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
