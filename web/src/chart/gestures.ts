import type { Engine } from './engine';
import { DRAG } from './pencil';
import type { Point } from './shapes';

/** 마우스, 손가락, 키보드를 차트의 움직임으로 바꾼다. 돌려준 함수를 부르면 모두 뗀다. */
export function attachGestures(host: HTMLElement, canvas: HTMLElement, engine: Engine): () => void {
  let drag: { kind: 'pan'; start: Point; last: Point; moved: boolean } | { kind: 'scale'; last: Point } | { kind: 'tool' } | null = null;
  const fingers = new Map<number, Point>();
  const off = new AbortController();
  const on = <K extends keyof HTMLElementEventMap>(el: HTMLElement, type: K, f: (e: HTMLElementEventMap[K]) => void) =>
    el.addEventListener(type, f, { signal: off.signal, passive: false });

  const pointOf = (e: { clientX: number; clientY: number }): Point => {
    const box = canvas.getBoundingClientRect();
    return { x: e.clientX - box.left, y: e.clientY - box.top };
  };
  const setMouse = (p: Point) => {
    const area = engine.areaAt(p);
    canvas.style.cursor = area === 'price' ? 'ns-resize' : area === 'other' ? 'default' : engine.usesTools ? engine.pencil.mouse : 'crosshair';
  };

  // ---- 포인터 ----

  // 가격 축을 손가락으로 끄는 동안에는 화면이 내려가지 않게 한다. 봉이 있는 곳은 그대로 화면을 내린다
  on(canvas, 'touchstart', (e) => {
    const [touch] = e.touches;
    if (touch && e.touches.length === 1 && engine.areaAt(pointOf(touch)) === 'price') e.preventDefault();
  });

  on(canvas, 'pointerdown', (e) => {
    if (e.button !== 0) return;
    canvas.setPointerCapture(e.pointerId);
    const p = pointOf(e);
    if (e.pointerType === 'touch') fingers.set(e.pointerId, p);
    if (fingers.size > 1) {
      engine.pencil.drop();
      drag = null;
      return;
    }
    if (engine.areaAt(p) === 'price') drag = { kind: 'scale', last: p };
    else if (engine.areaAt(p) === 'plot' && engine.usesTools && engine.pencil.down(p)) drag = { kind: 'tool' };
    else drag = { kind: 'pan', start: p, last: p, moved: false };
  });

  on(canvas, 'pointermove', (e) => {
    const p = pointOf(e);
    if (fingers.size > 1) return pinch(e.pointerId, p);
    if (drag?.kind === 'scale') {
      engine.scalePrice(p.y - drag.last.y);
      drag.last = p;
      return;
    }
    if (drag?.kind === 'pan') {
      drag.moved ||= Math.hypot(p.x - drag.start.x, p.y - drag.start.y) > DRAG;
      if (!drag.moved) return;
      canvas.style.cursor = 'grabbing';
      engine.pan(p.x - drag.last.x, p.y - drag.last.y);
      drag.last = p;
    }
    if (e.pointerType !== 'touch' || drag?.kind === 'tool') engine.hover(p); // 손가락으로 끌 때는 십자선이 방해된다
    if (!drag) setMouse(p);
  });

  /** 두 손가락 사이가 벌어진 만큼 확대하고, 가운데가 움직인 만큼 끈다. */
  function pinch(id: number, p: Point) {
    const [a, b] = [...fingers.values()] as [Point, Point];
    const before = { x: (a.x + b.x) / 2, gap: Math.abs(a.x - b.x) + Math.abs(a.y - b.y) };
    fingers.set(id, p);
    const [c, d] = [...fingers.values()] as [Point, Point];
    const x = (c.x + d.x) / 2;
    engine.pan(x - before.x);
    engine.zoom((Math.abs(c.x - d.x) + Math.abs(c.y - d.y)) / Math.max(1, before.gap), x);
  }

  on(canvas, 'pointerup', (e) => {
    const p = pointOf(e);
    if (drag?.kind === 'tool') engine.pencil.up(p);
    if (drag?.kind === 'pan' && !drag.moved && engine.areaAt(p) === 'plot') {
      engine.hover(p); // 손가락은 눌러야 십자선이 나온다
      engine.pick(engine.indexUnder(p));
    }
    end(e);
    setMouse(p);
  });
  on(canvas, 'pointercancel', (e) => {
    engine.pencil.drop();
    end(e);
  });
  // 브라우저는 누를 때 차트로 초점을 옮긴다. 글자를 넣는 칸은 그 뒤에 열어야 초점을 뺏기지 않는다
  on(canvas, 'click', (e) => engine.usesTools && engine.pencil.click(pointOf(e)));
  function end(e: PointerEvent) {
    fingers.delete(e.pointerId);
    drag = null;
  }

  on(canvas, 'pointerleave', (e) => {
    if (!drag && e.pointerType !== 'touch') engine.leave();
  });

  on(canvas, 'dblclick', (e) => {
    if (engine.areaAt(pointOf(e)) === 'price') engine.autoScale();
  });

  // 트랙패드에서 두 손가락을 벌려도 휠에는 ctrl 이 눌린 것으로 온다. 진짜로 눌렀는지는 키보드로 따로 본다
  let ctrlHeld = false;
  const watchCtrl = (e: KeyboardEvent) => { ctrlHeld = e.ctrlKey; };
  window.addEventListener('keydown', watchCtrl, { signal: off.signal });
  window.addEventListener('keyup', watchCtrl, { signal: off.signal });
  window.addEventListener('blur', () => { ctrlHeld = false; }, { signal: off.signal });

  on(canvas, 'wheel', (e) => {
    // Ctrl+휠(윈도우), Cmd+휠(맥)은 브라우저가 화면 크기를 바꾸는 데 쓰므로 뺏지 않는다
    if (e.metaKey || (e.ctrlKey && ctrlHeld)) return;
    const zooming = e.ctrlKey; // 두 손가락을 벌린 것
    const sideways = Math.abs(e.deltaX) > Math.abs(e.deltaY);
    // 작은 차트는 화면을 내리는 길목에 있으므로, 눌러서 고르기 전에는 스크롤을 뺏지 않는다
    if (engine.compact && !zooming && !sideways && document.activeElement !== host) return;
    e.preventDefault();
    const unit = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
    if (sideways && !zooming) engine.pan(-e.deltaX * unit);
    else engine.zoom(Math.exp(-e.deltaY * unit * (zooming ? 0.01 : 0.0015)), pointOf(e).x);
  });

  // ---- 키보드 ----

  on(host, 'keydown', (e) => {
    if (e.target !== host) return;
    if (!handleKey(e)) return;
    e.preventDefault();
    e.stopPropagation();
  });

  /** 차트가 쓴 키면 true */
  function handleKey(e: KeyboardEvent): boolean {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') return engine.undo();
    if (e.ctrlKey || e.metaKey || e.altKey) return false;
    switch (e.key) {
      case 'ArrowLeft':
      case 'ArrowRight': {
        const way = e.key === 'ArrowLeft' ? -1 : 1;
        if (e.shiftKey) engine.pan(-way * canvas.clientWidth * 0.1);
        else engine.step(way);
        return true;
      }
      case '+':
      case '=':
        engine.zoom(1.2);
        return true;
      case '-':
        engine.zoom(1 / 1.2);
        return true;
      case 'Home':
        engine.jumpToOldest();
        return true;
      case 'End':
        engine.jumpToLatest();
        return true;
      case 'Enter':
        engine.pick();
        return true;
      case 'Delete':
      case 'Backspace':
        return engine.usesTools && engine.pencil.removeSelected();
      case 'Escape':
        if (engine.pencil.cancel()) return true;
        engine.leave();
        return false;
      default:
        return false;
    }
  }

  on(host, 'blur', () => engine.leave());

  return () => off.abort();
}
