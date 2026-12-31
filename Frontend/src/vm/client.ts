import type { VmAnswer, VmCall, VmMethod, VmMethods } from "./api";

// Worker에 일을 한 번에 하나씩 맡긴다. 그만둔 일은 줄에서 빼고, 이미 돌고 있으면 Worker를 끝낸다(FE-VM-10).

export class Cancelled extends Error {
  constructor() {
    super("cancelled");
    this.name = "Cancelled";
  }
}
export const isCancelled = (error: unknown): boolean => error instanceof Cancelled;

interface Job {
  call: VmCall;
  resolve: (value: unknown) => void;
  reject: (error: unknown) => void;
  signal?: AbortSignal;
  onAbort?: () => void;
}

const STUBBORN = 120; // 이만큼(ms) 더 기다려도 끝나지 않으면 Worker를 끝낸다

type Spawn = () => Worker;
const spawnWorker: Spawn = () => new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });

export class VmClient {
  private worker: Worker | null = null;
  private queue: Job[] = [];
  private running: Job | null = null;
  private nextId = 1;
  private readonly spawn: Spawn;
  /** Worker를 새로 띄울 때마다 바뀐다. 이어받던 계산은 이 값이 바뀌면 사라진 것이다. */
  life = 0;

  constructor(spawn: Spawn = spawnWorker) {
    this.spawn = spawn;
  }

  call<M extends VmMethod>(method: M, args: VmMethods[M]["args"], signal?: AbortSignal): Promise<VmMethods[M]["result"]> {
    return new Promise((resolve, reject) => {
      if (signal?.aborted) return reject(new Cancelled());
      const job: Job = { call: { id: this.nextId++, method, args }, resolve: resolve as (value: unknown) => void, reject, signal };
      if (signal) {
        job.onAbort = () => this.cancel(job);
        signal.addEventListener("abort", job.onAbort, { once: true });
      }
      this.queue.push(job);
      this.pump();
    });
  }

  private pump(): void {
    if (this.running) return;
    const job = this.queue.shift();
    if (!job) return;
    this.running = job;
    if (!this.worker) {
      const worker = this.spawn();
      this.life += 1;
      worker.onmessage = (event: MessageEvent<VmAnswer>) => this.receive(event.data);
      worker.onerror = (event) => {
        event.preventDefault?.();
        this.restart(new Error("계산하는 프로그램이 멈췄어요. 다시 시작할게요."));
      };
      this.worker = worker;
    }
    this.worker.postMessage(job.call);
  }

  private receive(answer: VmAnswer): void {
    const job = this.running;
    if (!job || job.call.id !== answer.id) return;
    this.running = null;
    this.finish(job);
    if (job.signal?.aborted) job.reject(new Cancelled());
    else if (answer.ok) job.resolve(answer.result);
    else job.reject(new Error(answer.message));
    this.pump();
  }

  private finish(job: Job): void {
    if (job.onAbort) job.signal?.removeEventListener("abort", job.onAbort);
  }

  private cancel(job: Job): void {
    const place = this.queue.indexOf(job);
    if (place >= 0) {
      this.queue.splice(place, 1);
      job.reject(new Cancelled());
      return;
    }
    if (this.running !== job) return;
    job.reject(new Cancelled());
    setTimeout(() => {
      if (this.running === job) this.restart(new Cancelled());
    }, STUBBORN);
  }

  private restart(reason: Error): void {
    this.worker?.terminate();
    this.worker = null;
    const job = this.running;
    this.running = null;
    if (job) {
      this.finish(job);
      job.reject(reason);
    }
    this.pump();
  }
}

/** 이어받는 계산과 코드 검사. 짧은 일만 한다. */
export const liveVm = new VmClient();
/** 한 번에 끝내는 계산. 오래 걸릴 수 있고 언제든 그만둘 수 있다. */
export const batchVm = new VmClient();

const checked = new Map<string, Promise<VmMethods["check"]["result"]>>();

/** 같은 코드를 여러 화면이 검사하면 한 번만 한다. */
export function checkSource(source: string): Promise<VmMethods["check"]["result"]> {
  let answer = checked.get(source);
  if (!answer) {
    answer = liveVm.call("check", [source]);
    answer.catch(() => checked.delete(source));
    checked.set(source, answer);
    if (checked.size > 60) checked.delete(checked.keys().next().value as string);
  }
  return answer;
}
