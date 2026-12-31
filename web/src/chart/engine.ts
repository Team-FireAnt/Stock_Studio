import type { Epoch } from '../api/types';
import { num } from '../format';
import { serverNow } from '../state/clock';
import { onThemeChange } from '../state/theme';
import { barDuring, countBefore, endOf, lastAtOrBefore, TIME } from './bars';
import { describeBar } from './describe';
import { boxAt, makeFrame, type ChartKind, type Frame } from './frame';
import type { Model } from './model';
import { paintBase } from './paintBase';
import type { DealBox } from './paintNotes';
import { paintOverlay, type Cross } from './paintOverlay';
import { Pen } from './pen';
import { Pencil } from './pencil';
import { clamp, stretch, valueAt, type Range } from './scale';
import type { Point } from './shapes';
import { shapeStore } from './shapeStore';
import { joinSync, type SharedRange, type Span, type SyncGroup, type SyncMember } from './sync';
import { readTheme } from './theme';
import { countdown, isMinutes } from './time';
import type { UiStore } from './ui';
import {
  atLatest, carryView, clampView, indexAt, latestView, panBy, reveal, sinceView, startsOver, visibleRange, widthSince, xOf, zoomAt, type Scene,
  type Viewport,
} from './viewport';

export interface EngineInput {
  model: Model;
  kind: ChartKind;
  dots?: boolean;
  live: boolean;
  compact: boolean;
  tools: boolean;
  since: Epoch | null;
  /** since 부터 끝까지가 한 화면에 드는 것보다 더 줄이지 못하게 한다 */
  whole?: boolean;
  onPick?: (t: Epoch) => void;
  onNeedOlder?: () => void;
}

/** 마지막 봉이나 멈춘 봉으로 돌아가는 움직임의 길이(ms) */
const GLIDE = 160;
/** 옛 봉을 불렀는데 답이 없으면 다시 부를 때까지 기다리는 시간(ms) */
const ASK_AGAIN = 3_000;
/** 멈춘 봉을 놓는 가로 자리(0 왼쪽 끝 ~ 1 오른쪽 끝). 그 앞의 흐름을 볼 수 있게 오른쪽에 치우쳐 둔다 */
const CURSOR_AT = 0.7;
/** 너비나 높이가 이보다 작으면 범례를 접는다 */
const SMALL = 420;
/** 비교 선의 왼쪽 축 너비 */
const COMPARE_AXIS = 54;
/** 봉이 끝나고 다음 봉의 첫 체결을 기다리는 시간(초). 이름표가 깜빡이지 않게 그동안 00:00 을 둔다 */
const NEXT_BAR = 5;

const sceneOf = ({ model: { symbol, tf, cursor }, since }: EngineInput): Scene => ({ symbol, tf, since, paused: cursor !== null });

/** 브라우저가 알려 준 기기 픽셀 수. 개발자 도구로 화면 배율을 흉내 낼 때는 배율이 빠진 값이 오므로, 어림한 값과 비슷할 때만 믿는다. */
const devicePixels = (guess: number, exact = guess) => Math.round(Math.abs(exact - guess) < 1 ? exact : guess);

/**
 * 캔버스 두 장을 맡는다. 아래 장에는 봉과 축을, 위 장에는 십자선과 사용자가 그린 것을 그린다.
 * 바뀐 것이 있을 때만 다음 화면 갱신에 맞춰 한 번 그린다.
 */
export class Engine implements SyncMember {
  readonly pencil: Pencil;
  private input: EngineInput | null = null;
  private theme = readTheme();
  private size = { width: 0, height: 0, dpr: 1 };
  /** 가격 축의 너비. shared 는 함께 보는 차트 가운데 가장 넓은 것 */
  private axis = { own: 0, shared: 0 };
  /** 범례의 높이. used 만큼 봉을 내려 그린다 */
  private legend = { height: 0, used: 0 };

  /** 봉이 없거나 처음부터 다시 맞춰야 하면 null */
  private view: Viewport | null = null;
  /** 아직 끌거나 확대하지 않았다. 그동안은 봉이 늘거나 크기가 바뀌면 화면에 다시 맞춘다 */
  private untouched = true;
  /** 가격 축을 끌어서 정한 범위. null 이면 보이는 봉에 맞춘다 */
  private manual: Range | null = null;
  private glide: { from: number; to: number; start: number } | null = null;

  private pointer: Point | null = null;
  private cross: Cross | null = null;

  private frame: Frame | null = null;
  private deals: DealBox[] = [];
  /** 마우스를 올려 펼쳐 놓은 겹친 점들의 번호 */
  private openPile: number | null = null;
  /** 지금 화면에 적혀 있는 남은 시간 */
  private rest: string | null = null;
  private baseStale = true;
  private request = 0;
  private asked = { oldest: 0, at: 0 };

  private sync: { name: string; group: SyncGroup; leave: () => void } | null = null;
  private shapes: { symbol: string; leave: () => void } | null = null;
  private readonly cleanup: (() => void)[] = [];

  constructor(
    host: HTMLElement,
    private readonly key: HTMLElement,
    private readonly base: HTMLCanvasElement,
    private readonly overlay: HTMLCanvasElement,
    private readonly ui: UiStore,
  ) {
    this.pencil = new Pencil({
      symbol: () => this.input!.model.symbol,
      frame: () => this.frame,
      redraw: () => this.redraw(false),
      onTool: (tool) => {
        overlay.style.touchAction = tool === 'cursor' ? '' : 'none'; // 손가락으로 위아래로 그을 때 화면이 내려가지 않게
        ui.set({ tool, typing: null });
      },
      onType: (at, point) => ui.set({ typing: { at, point } }),
    });
    const resize = new ResizeObserver((entries) => {
      for (const entry of entries) if (entry.target === host) this.resize(entry);
      else this.legendResized(entry.contentRect.height);
    });
    resize.observe(key); // 처음 그릴 때 범례의 높이를 알 수 있게 먼저 본다
    // 기기 픽셀로 센 크기를 받아야 캔버스가 번지지 않는다. 사파리는 이 값을 주지 않아서 resize 에서 직접 계산한다
    resize.observe(host, 'devicePixelContentBoxSize' in ResizeObserverEntry.prototype ? { box: 'device-pixel-content-box' } : undefined);
    const clock = setInterval(() => {
      if (this.countdown() !== this.rest) this.redraw();
    }, 500);
    const relook = () => {
      this.theme = readTheme();
      this.redraw();
    };
    document.fonts.addEventListener('loadingdone', relook); // 글꼴이 늦게 오면 글자 너비가 달라진다
    this.cleanup.push(
      () => resize.disconnect(),
      () => clearInterval(clock),
      () => cancelAnimationFrame(this.request),
      () => document.fonts.removeEventListener('loadingdone', relook),
      onThemeChange(relook),
    );
  }

  destroy() {
    this.sync?.leave();
    this.shapes?.leave();
    this.cleanup.forEach((f) => f());
  }

  // ---- 밖에서 바꾸는 것 ----

  update(next: EngineInput) {
    const prev = this.input;
    this.input = next;
    const { symbol, bars, cursor } = next.model;
    if (this.shapes?.symbol !== symbol) {
      this.shapes?.leave();
      this.shapes = { symbol, leave: shapeStore.subscribe(symbol, () => this.redraw(false)) };
    }
    const moved = !this.untouched && bars.length > 0; // 봉을 새로 읽느라 비어 있으면 지킬 자리가 없다
    if (!prev || startsOver(sceneOf(prev), sceneOf(next), moved)) {
      this.view = this.manual = this.glide = null;
      this.untouched = true;
      this.asked = { oldest: 0, at: 0 };
      this.setCross(null);
      this.pencil.cancel();
    } else if (prev.model.bars !== bars) {
      this.carry(prev.model);
    }
    if (prev?.tools && !next.tools) this.pencil.cancel();
    if (cursor && cursor.t !== prev?.model.cursor?.t) this.showCursor();
    this.redraw();
  }

  /** 봉이 늘거나 바뀌어도 보던 자리와 십자선이 가리키던 봉을 지킨다. */
  private carry(before: Model) {
    const { bars, cursor } = this.input!.model;
    const paused = cursor !== null && cursor.index < bars.length - 1;
    if (this.view) this.view = !bars.length || (this.untouched && !paused) ? null : carryView(this.view, this.plotWidth, before.bars, bars);
    const t = this.cross && !this.pointer && before.bars[this.cross.index]?.[TIME];
    if (t) this.cross = { index: Math.max(0, lastAtOrBefore(bars, t)), y: null };
    this.ui.set({ index: this.crossIndex });
  }

  setSync(name: string | undefined) {
    if (this.sync?.name === name) return;
    this.sync?.leave();
    this.axis.shared = 0;
    this.sync = name ? { name, ...joinSync(name, this) } : null;
    this.redraw();
  }

  /** 그린 것을 한 단계 되돌린다. 그리기 도구가 없는 차트면 false */
  undo(): boolean {
    if (this.usesTools) shapeStore.undo(this.input!.model.symbol);
    return this.usesTools;
  }

  get compact() {
    return this.input?.compact ?? false;
  }
  get usesTools() {
    return this.input?.tools ?? false;
  }

  // ---- 보는 구간 ----

  /** 봉을 이 너비보다 좁게 줄이지 못한다. whole 이면 since 부터 끝까지가 한 화면에 드는 너비이고, 아니면 0 이다 */
  private get least(): number {
    const input = this.input;
    if (!input?.whole || input.since === null) return 0;
    return widthSince(this.plotWidth, this.count, countBefore(input.model.bars, input.since));
  }

  /** 차트를 오른쪽으로 dx, 아래로 dy 만큼 끈다. 위아래는 가격 축을 손으로 맞춰 둔 동안에만 움직인다. */
  pan(dx: number, dy = 0) {
    if (!this.view) return;
    const box = this.frame?.boxes[0];
    if (this.manual && box) {
      const by = valueAt(box, 0) - valueAt(box, dy);
      this.manual = { min: this.manual.min + by, max: this.manual.max + by };
    }
    this.look(panBy(this.view, this.plotWidth, this.count, dx, this.least));
  }

  /** x 에 있는 봉을 그 자리에 두고 확대한다. x 를 주지 않으면 십자선이 놓인 봉, 마지막 봉, 화면 가운데 순으로 있는 것을 기준으로 한다. */
  zoom(factor: number, x?: number) {
    if (!this.view) return;
    const width = this.plotWidth;
    const pin = this.cross?.index ?? (atLatest(this.view, this.count) ? this.count - 1 : null);
    const anchor = x !== undefined ? x - this.left : pin === null ? width / 2 : xOf(this.view, width, pin);
    this.look(zoomAt(this.view, width, this.count, clamp(anchor, 0, width), factor, this.least));
  }

  jumpToLatest() {
    if (this.view) this.jump(this.count - 1, latestView(this.plotWidth, this.count, this.view.barW).right);
  }

  /** 떠나온 자리로 돌아간다. 멈춰 있는 차트에서는 멈춘 봉이고, 아니면 마지막 봉이다. */
  jumpBack() {
    const cursor = this.input?.model.cursor;
    if (!cursor) return this.jumpToLatest();
    if (this.view) this.jump(cursor.index, reveal(this.view, this.plotWidth, this.count, cursor.index, CURSOR_AT).right);
  }

  /** 십자선을 지우고 봉 하나를 소리로 읽으면서, 오른쪽 끝이 to 가 될 때까지 미끄러진다. */
  private jump(index: number, to: number) {
    this.pointer = null;
    this.setCross(null, null, describeBar(this.input!.model, index));
    const { barW, right } = this.view!;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return this.look({ barW, right: to });
    const screen = this.plotWidth / barW;
    const from = clamp(right, to - screen, to + screen); // 멀리 있으면 마지막 한 화면만 움직인다
    this.look({ barW, right: from });
    this.glide = { from, to, start: performance.now() };
  }

  jumpToOldest() {
    if (this.view && this.count) this.stand(0);
  }

  /** 가격 축을 dy 만큼 끌어 늘이거나 줄인다. */
  scalePrice(dy: number) {
    const box = this.frame?.boxes[0];
    if (!box || !this.count) return;
    this.manual = stretch(this.manual ?? { min: box.min, max: box.max }, Math.exp(dy * 0.006));
    this.redraw();
  }

  autoScale() {
    this.manual = null;
    this.redraw();
  }

  /** 사용자가 고른 구간으로 옮기고 함께 보는 차트에 알린다. */
  private look(view: Viewport) {
    this.view = clampView(view, this.plotWidth, this.count, this.least);
    this.untouched = false;
    this.glide = null;
    this.shareRange();
    this.redraw();
  }

  /** 멈춘 시각이 화면 밖에 있으면 보이게 옮긴다. */
  private showCursor() {
    const cursor = this.input!.model.cursor;
    if (this.view && cursor) this.view = reveal(this.view, this.plotWidth, this.count, cursor.index, CURSOR_AT);
  }

  /** 왼쪽 끝에 가까워지거나, 보이는 지표의 값이 정해지는 데 봉이 모자라면 옛 봉을 부른다. */
  private askOlder() {
    const { model, onNeedOlder } = this.input!;
    const oldest = model.bars[0]?.[TIME];
    if (!this.view || oldest === undefined || !onNeedOlder) return;
    const seen = this.plotWidth / this.view.barW;
    if (this.view.right - seen - model.warmup > Math.max(20, seen * 0.5)) return;
    if (this.asked.oldest === oldest && performance.now() - this.asked.at < ASK_AGAIN) return;
    this.asked = { oldest, at: performance.now() };
    onNeedOlder();
  }

  // ---- 십자선 ----

  hover(p: Point) {
    this.pointer = p;
    this.followPointer();
    if (this.usesTools) this.pencil.move(p);
  }

  leave() {
    this.pointer = null;
    this.setCross(null);
  }

  /** 십자선을 포인터 아래의 봉에 붙인다. 포인터가 가만히 있어도 차트가 움직이면 다시 붙여야 한다. */
  private followPointer() {
    const f = this.frame;
    if (!this.pointer || !f) return;
    const { x, y } = this.pointer;
    if (x < f.left || x > f.right || y > f.bottom) return this.setCross(null);
    // 펼친 줄 위에 있는 동안은 그대로 두고, 겹친 점에 닿으면 그 점들을 펼친다
    const kept = this.opened();
    const inside = kept.length > 0 && Math.abs(kept[0]!.x - x) <= 12
      && y >= Math.min(...kept.map((d) => d.y)) - 12 && y <= Math.max(...kept.map((d) => d.y)) + 12;
    if (!inside) this.openPile = this.deals.find((d) => d.open && Math.hypot(d.x - x, d.y - y) <= d.half + 4)?.pile ?? null;
    const placed = [...this.deals.filter((d) => !d.open || d.pile !== this.openPile), ...this.opened()];
    // 겹쳐 있던 점은 서로 가까워서 바로 그 점 위에 있을 때만 고른다
    const near = placed.filter((d) => Math.abs(d.x - x) <= (d.open ? d.half + 4 : Math.max(d.half, 14)) && Math.abs(d.y - y) <= (d.open ? d.half + 4 : 16));
    near.sort((a, b) => Math.hypot(a.x - x, a.y - y) - Math.hypot(b.x - x, b.y - y));
    this.setCross({ index: Math.max(0, this.indexUnder(this.pointer)), y }, near[0]);
  }

  /** 펼쳐 놓은 점들. 자리는 펼친 자리다 */
  private opened(): DealBox[] {
    return this.deals.flatMap((d) => (d.open && d.pile === this.openPile ? [{ ...d, ...d.open }] : []));
  }

  private setCross(cross: Cross | null, deal: DealBox | null = null, spoken = '') {
    this.cross = cross;
    this.ui.set({ index: this.crossIndex, deal, spoken });
    this.sync?.group.crosshair(this, this.crossSpan);
    this.redraw(!cross && this.legend.used !== this.legend.height);
  }

  private get crossIndex() {
    return this.cross && this.cross.index < this.count ? this.cross.index : null;
  }
  private get crossSpan(): Span | null {
    const index = this.crossIndex;
    if (index === null) return null;
    const { bars, tf } = this.input!.model;
    const start = bars[index]![TIME];
    return [start, endOf(bars[index]!, tf)];
  }

  /** 키보드로 십자선을 봉 몇 개만큼 옮긴다. */
  step(by: number) {
    if (this.view && this.count) this.stand(clamp(this.cross ? this.cross.index + by : Math.floor(this.view.right), 0, this.count - 1));
  }

  /** 십자선을 봉 하나에 세우고 그 봉을 소리로 읽는다. */
  private stand(index: number) {
    this.pointer = null;
    this.look(reveal(this.view!, this.plotWidth, this.count, index));
    this.setCross({ index, y: null }, this.deals.find((d) => d.deal.index === index) ?? null, describeBar(this.input!.model, index));
  }

  /** 봉을 고른다. 번호를 주지 않으면 십자선이 놓인 봉이다. */
  pick(index = this.cross?.index) {
    const bar = index === undefined ? undefined : this.input?.model.bars[index];
    if (bar) this.input!.onPick?.(bar[TIME]);
  }

  // ---- 다른 차트와 맞추기 ----

  onCrosshair(span: Span | null) {
    const model = this.input?.model;
    if (!model) return;
    const index = span === null ? -1 : barDuring(model.bars, model.tf, ...span);
    this.pointer = null;
    this.cross = this.shows(index) ? { index, y: null } : null;
    this.ui.set({ index: this.crossIndex, deal: null, spoken: '' });
    this.redraw(false);
  }

  /**
   * 봉이 화면 안에 있는지. 단위가 다른 차트가 가리킨 때의 봉은 화면 밖에 있는 일이 많다. 선은 보이지 않는데 값만 바뀌면
   * 보이는 봉의 값으로 읽힌다. 봉이 바뀌어 아직 다시 맞추지 않은 사이에는 마지막으로 그린 자리로 본다.
   */
  private shows(index: number): boolean {
    const view = this.view ?? this.frame?.view;
    if (!view) return false;
    const { from, to } = visibleRange(view, this.plotWidth, this.count);
    return index >= from && index <= to;
  }

  onRange(range: SharedRange) {
    const model = this.input?.model;
    if (!model?.bars.length || !this.size.width || range.tf !== model.tf) return;
    const right = Math.max(0, lastAtOrBefore(model.bars, range.t)) + range.extra;
    this.view = clampView({ right, barW: this.plotWidth / range.count }, this.plotWidth, this.count, this.least);
    this.untouched = false;
    this.glide = null;
    this.redraw();
  }

  onAxis(width: number) {
    if (this.axis.shared === width) return;
    this.axis.shared = width;
    if (this.untouched) this.view = null; // 봉을 그리는 곳의 너비가 달라졌다. 다시 맞춰야 옆 차트와 같은 구간을 본다
    this.redraw();
  }

  private shareRange() {
    if (!this.sync || !this.view || !this.count) return;
    const { bars, tf } = this.input!.model;
    const at = clamp(Math.floor(this.view.right), 0, this.count - 1);
    this.sync.group.range(this, { tf, t: bars[at]![TIME], extra: this.view.right - at, count: this.plotWidth / this.view.barW });
  }

  // ---- 자리 ----

  private get count() {
    return this.input?.model.bars.length ?? 0;
  }
  private get left() {
    return this.input?.model.compare && !this.compact ? COMPARE_AXIS : 0;
  }
  private get axisW() {
    return Math.max(this.axis.own, this.axis.shared);
  }
  private get plotWidth() {
    return Math.max(1, this.size.width - this.left - this.axisW);
  }

  areaAt(p: Point): 'plot' | 'price' | 'other' {
    const f = this.frame;
    if (!f || p.y > f.bottom || p.x < f.left) return 'other';
    return p.x <= f.right ? 'plot' : boxAt(f, p.y) === 0 ? 'price' : 'other';
  }

  indexUnder(p: Point): number {
    return this.view ? Math.round(indexAt(this.view, this.plotWidth, p.x - this.left)) : -1;
  }

  // ---- 그리기 ----

  /** 다음 화면 갱신 때 그린다. base 가 false 면 위 캔버스만 다시 그린다. */
  redraw(base = true) {
    this.baseStale ||= base;
    if (!this.request) this.request = requestAnimationFrame(() => this.draw());
  }

  private resize(entry: ResizeObserverEntry) {
    const dpr = window.devicePixelRatio;
    const exact = entry.devicePixelContentBoxSize?.[0];
    const w = devicePixels(entry.contentRect.width * dpr, exact?.inlineSize);
    const h = devicePixels(entry.contentRect.height * dpr, exact?.blockSize);
    if (w === this.base.width && h === this.base.height && dpr === this.size.dpr) return;
    this.size = { width: w / dpr, height: h / dpr, dpr };
    for (const canvas of [this.base, this.overlay]) {
      canvas.width = w;
      canvas.height = h;
    }
    this.ui.set({ small: Math.min(this.size.width, this.size.height) < SMALL });
    if (this.untouched) this.view = null;
    this.baseStale = true;
    this.draw(); // 크기를 바꾸면 캔버스가 비워지므로 다음 갱신을 기다리지 않는다
  }

  private legendResized(height: number) {
    this.legend.height = height;
    this.redraw();
  }

  /** 분봉이 끝날 때까지 남은 시간. 더 긴 봉은 장이 닫히거나 해가 바뀌어야 끝나고, 틱은 끝을 기다릴 것이 없다. */
  private countdown(): string | null {
    if (!this.input?.live) return null;
    const { bars, tf, cursor } = this.input.model;
    const last = bars.at(-1);
    if (!last || cursor || !isMinutes(tf)) return null;
    const left = endOf(last, tf) - serverNow();
    return left > -NEXT_BAR ? countdown(left) : null;
  }

  private draw() {
    const { input } = this;
    cancelAnimationFrame(this.request);
    this.request = -1; // 그리는 동안 바뀐 것은 이번에 함께 그리므로 다음 갱신을 또 부르지 않게 한다
    try {
      if (input && this.size.width && this.size.height) {
        if (this.baseStale) {
          this.drawBase(input);
          this.followPointer();
        }
        paintOverlay({ ...this.frame!, pen: this.penFor(this.overlay) }, this.cross, input.tools ? this.pencil : null, this.cross ? this.opened() : []);
      }
    } finally {
      this.request = 0; // 그리다 실패해도 다음에 바뀐 것은 다시 그린다
    }
    if (this.glide) this.redraw();
  }

  private penFor(canvas: HTMLCanvasElement) {
    return new Pen(canvas.getContext('2d')!, this.size.dpr, this.theme, this.compact ? 11 : 12);
  }

  private drawBase({ model, kind, dots, compact }: EngineInput) {
    const pen = this.penFor(this.base);
    this.axis.own = Math.ceil(Math.max(compact ? 50 : 60, pen.measure(num(model.highest), { weight: 600 }) + 16));
    this.sync?.group.axisWidth(this, this.axis.own);
    // 십자선을 옮기는 동안에는 숫자의 길이 때문에 범례의 줄 수가 바뀌어도 봉이 들썩이지 않게 한다
    if (!this.cross || !this.legend.used) this.legend.used = this.legend.height;
    this.settleView();

    const { left, axisW } = this;
    const axisH = compact ? 20 : 24;
    this.rest = this.countdown();
    this.frame = makeFrame({
      pen, model, kind, dots, compact, width: this.size.width, height: this.size.height, left, axisW, axisH, legendH: this.legend.used,
      legendW: compact ? 0 : Math.max(0, ...[...this.key.children].map((row) => (row as HTMLElement).offsetWidth)),
      view: this.view ?? { right: 0, barW: 8 }, manual: this.manual,
    });
    this.deals = paintBase(this.frame, this.rest);
    this.baseStale = false;

    const tops = this.frame.boxes.map((b) => b.y0);
    const known = this.ui.get().tops;
    this.ui.set({
      away: this.away(), scaled: this.manual !== null, left, axisW, axisH,
      tops: tops.join() === known.join() ? known : tops,
    });
    this.askOlder();
  }

  /** 돌아갈 봉이 화면 밖에 있으면 어느 쪽에 있는지 */
  private away(): 'left' | 'right' | null {
    if (!this.view) return null;
    const { cursor } = this.input!.model;
    if (!cursor) return this.view.right < this.count - 1.5 ? 'right' : null;
    const { from, to } = this.frame!;
    return cursor.index < 0 ? null : cursor.index < from ? 'left' : cursor.index > to ? 'right' : null;
  }

  /** 그리기 직전에 보는 구간을 확정한다. */
  private settleView() {
    if (!this.count) return;
    if (!this.view) {
      const { model: { bars }, since } = this.input!;
      this.view = since === null
        ? latestView(this.plotWidth, this.count)
        : sinceView(this.plotWidth, this.count, countBefore(bars, since));
      this.showCursor();
    }
    if (this.glide) {
      const { from, to, start } = this.glide;
      const done = Math.min(1, (performance.now() - start) / GLIDE);
      this.view = { ...this.view, right: from + (to - from) * (1 - (1 - done) ** 3) };
      if (done === 1) this.glide = null;
      this.shareRange();
    }
    this.view = clampView(this.view, this.plotWidth, this.count, this.least);
  }

  /**
   * t 가 든 봉이 가운데에 오도록 미끄러진다. until 을 주면 그때까지가 한 화면에 들 때 그 구간의 한가운데를 가운데에 둔다.
   * 끝에 닿아 더 갈 수 없으면 갈 수 있는 데까지만 간다.
   */
  show(t: Epoch, until: Epoch | null = null) {
    if (!this.view || !this.input) return;
    const { bars } = this.input.model;
    const first = lastAtOrBefore(bars, t);
    if (first < 0) return;
    const last = until === null ? first : Math.max(first, lastAtOrBefore(bars, until));
    const width = this.plotWidth;
    const fits = (last - first) * this.view.barW <= width * 0.9;
    const middle = fits ? (first + last) / 2 : first;
    const to = clampView({ ...this.view, right: middle + width / 2 / this.view.barW }, width, this.count).right;
    if (Math.abs(to - this.view.right) > 0.01) this.jump(first, to);
  }
}
