import wasmUrl from "@alchemy/alchemy.wasm?url";
import type { Alchemy, VmAnswer, VmCall } from "./api";

// Alchemy VM을 화면과 다른 길에서 돌린다. 오래 걸려도 화면이 멈추지 않는다(6장).

let vm: Promise<Alchemy> | null = null;

function load(): Promise<Alchemy> {
  vm ??= (async () => {
    const [{ loadAlchemy }, response] = await Promise.all([import("@alchemy/alchemy.js"), fetch(wasmUrl)]);
    if (!response.ok) throw new Error("Alchemy VM 파일을 받지 못했어요.");
    return (await loadAlchemy(await response.arrayBuffer())) as unknown as Alchemy;
  })();
  vm.catch(() => {
    vm = null; // 다음 계산에서 다시 받아 본다
  });
  return vm;
}

/** 숫자 배열은 베끼지 않고 넘긴다. */
function buffersOf(result: unknown): Transferable[] {
  const answer = (result as { result?: unknown } | null)?.result ?? result;
  const plots = (answer as { plots?: { values: unknown }[] } | null)?.plots ?? [];
  const buffers = new Set<ArrayBuffer>();
  for (const plot of plots) if (plot.values instanceof Float64Array) buffers.add(plot.values.buffer as ArrayBuffer);
  return [...buffers];
}

self.onmessage = async (event: MessageEvent<VmCall>) => {
  const { id, method, args } = event.data;
  let answer: VmAnswer;
  try {
    const alchemy = await load();
    const run = alchemy[method] as (...values: unknown[]) => unknown;
    answer = { id, ok: true, result: run.apply(alchemy, args) };
  } catch (error) {
    answer = { id, ok: false, message: error instanceof Error ? error.message : String(error) };
  }
  (self as unknown as Worker).postMessage(answer, answer.ok ? buffersOf(answer.result) : []);
};
