import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { marketState } from "@/lib/clock";
import { marketSocket } from "@/lib/market-socket";
import { useStore } from "@/lib/store";
import { cumOf, sizeOf, tapeOf, type Tape } from "@/lib/tape";
import type { TickRow, TradeStats } from "@/lib/types";
import { TradeTally } from "./tally";

const REDRAW = 200; // 체결이 몰려도 0.2초에 한 번만 다시 그린다

/** 한 종목의 체결. 바뀔 때마다 `version`이 는다. */
export function useTape(code: string): { tape: Tape; version: number } {
  const tape = useMemo(() => tapeOf(code), [code]);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null;
    const stop = tape.subscribe(() => {
      timer ??= setTimeout(() => {
        timer = null;
        setVersion((now) => now + 1);
      }, REDRAW);
    });
    return () => {
      stop();
      if (timer) clearTimeout(timer);
    };
  }, [tape]);
  return { tape, version };
}

/** 가격대별 거래량과 체결강도. 서버가 센 것에 그 뒤의 체결을 더해 간다(FE-TICK-08). */
export function useTally(code: string): { tally: TradeTally | null; error: unknown; reload: () => void } {
  const { tape, version } = useTape(code);
  const [state, setState] = useState<{ code: string; tally: TradeTally | null; error: unknown }>({ code, tally: null, error: null });
  const reading = useRef(0);
  const read = useCallback(async () => {
    const turn = (reading.current += 1);
    try {
      const stats = await api.get<TradeStats>("/api/trade-stats", { code });
      if (turn === reading.current) setState({ code, tally: new TradeTally(stats), error: null });
    } catch (error) {
      if (turn === reading.current) setState((now) => (now.code === code && now.tally ? now : { code, tally: null, error }));
    }
  }, [code]);
  const day = useStore(marketState)?.day; // 거래일이 바뀌면 그날의 것을 처음부터 다시 센다
  useEffect(() => {
    void read();
    const stop = marketSocket.onReconnect(() => void read());
    return () => {
      reading.current += 1;
      stop();
    };
  }, [read, day]);

  const tally = state.code === code ? state.tally : null;
  // 읽은 뒤에 온 체결을 더한다. 사이가 비었으면 처음부터 다시 읽는다.
  useMemo(() => {
    if (tally && !tally.follow(tape.rows)) void read();
  }, [tally, tape, version, read]);
  return { tally, error: state.code === code ? state.error : null, reload: () => void read() };
}

export const isUp = (row: TickRow): boolean => row[5] === "buy";
export { cumOf, sizeOf };
