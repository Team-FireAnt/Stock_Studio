import {
  useCallback, useEffect, useId, useLayoutEffect, useRef, useState,
  type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type ReactNode, type Ref,
} from "react";
import { createPortal } from "react-dom";
import { ApiError, reasonOf } from "@/lib/api";
import { percent, toneOf } from "@/lib/format";
import { createStore, useStore } from "@/lib/store";
import { Icon, type IconName } from "./Icon";

// 여러 화면이 함께 쓰는 작은 부품.

export function classes(...names: (string | false | null | undefined)[]): string {
  return names.filter(Boolean).join(" ");
}

/** 종목의 첫 글자를 담은 동그라미. 색은 코드로 정해 늘 같다. */
export function Avatar({ code, name, size = 32 }: { code: string; name: string; size?: number }) {
  let hash = 7;
  for (const letter of code) hash = (hash * 31 + letter.charCodeAt(0)) >>> 0;
  const tint = hash % 6;
  return (
    <span
      className="avatar" aria-hidden="true"
      style={{ width: size, height: size, fontSize: Math.round(size * 0.41), background: `var(--avatar-${tint}-bg)`, color: `var(--avatar-${tint}-text)` }}
    >
      {name.slice(0, 1)}
    </span>
  );
}

export function Change({ value, digits = 2 }: { value: number | null | undefined; digits?: number }) {
  return <span className={toneOf(value)}>{percent(value, digits)}</span>;
}

export function Segmented<T extends string>({ value, options, onChange, label, wide }: {
  value: T; options: { value: T; label: ReactNode; title?: string; disabled?: boolean }[]; onChange: (value: T) => void; label: string; wide?: boolean;
}) {
  return (
    <div className={classes("segmented", wide && "wide")} role="group" aria-label={label}>
      {options.map((option) => (
        <button key={option.value} type="button" title={option.title} disabled={option.disabled} aria-pressed={option.value === value} onClick={() => onChange(option.value)}>
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function Tabs<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: ReactNode }[]; onChange: (value: T) => void; label: string;
}) {
  const move = (event: ReactKeyboardEvent) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const index = options.findIndex((option) => option.value === value);
    const next = options[(index + step + options.length) % options.length];
    onChange(next.value);
    (event.currentTarget.children[options.indexOf(next)] as HTMLElement | undefined)?.focus();
    event.preventDefault();
  };
  return (
    <div className="tabs" role="tablist" aria-label={label} onKeyDown={move}>
      {options.map((option) => (
        <button key={option.value} type="button" role="tab" className="tab" aria-selected={option.value === value} tabIndex={option.value === value ? 0 : -1} onClick={() => onChange(option.value)}>
          {option.label}
        </button>
      ))}
    </div>
  );
}

/** 값이 없을 때. 까닭을 문장으로 적는다. */
export function Empty({ title, children, action, icon }: { title: string; children?: ReactNode; action?: ReactNode; icon?: IconName }) {
  return (
    <div className="empty">
      {icon && <Icon name={icon} size={24} />}
      <strong>{title}</strong>
      {children && <span>{children}</span>}
      {action}
    </div>
  );
}

/** 읽지 못했을 때. 다시 해도 같은 답이면 다시 시도 단추를 두지 않는다(FE-UI-04). */
export function Problem({ error, onRetry, title = "읽지 못했어요" }: { error: unknown; onRetry?: () => void; title?: string }) {
  const permanent = error instanceof ApiError && error.permanent;
  return (
    <Empty title={title} action={!permanent && onRetry ? <button type="button" className="button small" onClick={onRetry}>다시 읽기</button> : undefined}>
      {reasonOf(error)}
    </Empty>
  );
}

export function Skeleton({ rows = 3, height = 20 }: { rows?: number; height?: number }) {
  return (
    <div className="skeleton" aria-label="불러오는 중" role="status">
      {Array.from({ length: rows }, (_, index) => <span key={index} style={{ height }} />)}
    </div>
  );
}

/** 읽은 값, 실패, 읽는 중을 가려 보여 준다. 마지막 값이 있으면 실패해도 그 값을 보여 준다. */
export function Loaded<T>({ query, children, rows, empty }: {
  query: { data: T | undefined; error: unknown; loading: boolean; reload: () => unknown };
  children: (data: T) => ReactNode; rows?: number; empty?: ReactNode;
}) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.error) return <Problem error={query.error} onRetry={() => void query.reload()} />;
  return <>{empty ?? <Skeleton rows={rows} />}</>;
}

/** 부른 곳 아래에 뜨는 창. 바깥을 누르거나 Esc를 누르면 닫힌다. */
export function Popover({ anchor, onClose, children, align = "left", width, className, label, gap = 6, below: onlyBelow = false }: {
  anchor: HTMLElement | null; onClose: () => void; children: ReactNode; align?: "left" | "right"; width?: number; className?: string; label?: string;
  /** 늘 아래에 연다. 아래가 모자라면 위로 뒤집지 않고, 뒤의 화면을 모자란 만큼 올린다. */
  below?: boolean;
  /** 부른 곳과의 틈. 0보다 작으면 테두리가 겹쳐 하나로 이어져 보인다. */
  gap?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<CSSProperties>({ visibility: "hidden" });
  const placed = place.visibility === undefined;
  const close = useRef(onClose);
  close.current = onClose;

  // 열리면 초점을 옮겨 키보드로 이어서 쓸 수 있게 한다. 자리를 잡기 전에는 숨어 있어서 초점을 받지 못한다.
  useEffect(() => {
    if (placed) (box.current?.querySelector<HTMLElement>("[data-autofocus]") ?? box.current)?.focus({ preventScroll: true });
  }, [placed]);

  useLayoutEffect(() => {
    if (!anchor || !box.current) return;
    let made = false;
    const makeRoom = (short: number) => {
      if (made) return;
      made = true;
      for (let parent = anchor.parentElement; parent; parent = parent.parentElement) {
        const flow = getComputedStyle(parent).overflowY;
        if ((flow === "auto" || flow === "scroll") && parent.scrollHeight > parent.clientHeight) return parent.scrollBy({ top: short });
      }
      window.scrollBy({ top: short });
    };
    const position = () => {
      const target = anchor.getBoundingClientRect();
      const own = box.current!.getBoundingClientRect();
      const edge = 8;
      let left = align === "right" ? target.right - own.width : target.left;
      left = Math.max(edge, Math.min(window.innerWidth - own.width - edge, left));
      const below = target.bottom + gap;
      const room = window.innerHeight - below - edge;
      const flip = !onlyBelow && own.height > room && target.top > room;
      if (onlyBelow && box.current!.scrollHeight > room) makeRoom(box.current!.scrollHeight - room);
      box.current!.dataset.side = flip ? "above" : "below";
      setPlace({
        left, top: flip ? Math.max(edge, target.top - gap - own.height) : below,
        maxHeight: flip ? target.top - gap - edge : Math.max(160, room),
      });
    };
    // 뒤의 화면을 굴리면 단추를 따라간다. 창 안을 굴리는 것은 상관없다.
    const scrolled = (event: Event) => {
      if (!(event.target instanceof Node) || !box.current?.contains(event.target)) position();
    };
    position();
    const observer = new ResizeObserver(position);
    observer.observe(box.current);
    window.addEventListener("resize", position);
    window.addEventListener("scroll", scrolled, true);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", scrolled, true);
    };
  }, [anchor, align, gap, onlyBelow]);

  useEffect(() => {
    const press = (event: PointerEvent) => {
      const target = event.target as Node;
      if (box.current?.contains(target) || anchor?.contains(target)) return;
      if ((target as Element).closest?.("[data-popover]") && !box.current?.contains(target)) return;
      close.current();
    };
    const key = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      close.current();
      anchor?.focus();
    };
    document.addEventListener("pointerdown", press, true);
    document.addEventListener("keydown", key, true);
    return () => {
      document.removeEventListener("pointerdown", press, true);
      document.removeEventListener("keydown", key, true);
    };
  }, [anchor]);

  return createPortal(
    <div ref={box} data-popover="" role="dialog" tabIndex={-1} aria-label={label} className={classes("popover", className)} style={{ position: "fixed", overflow: "auto", width, ...place }}>
      {children}
    </div>,
    document.body,
  );
}

/** 누르면 창이 뜨는 단추. */
export function PopoverButton({ button, children, align, width, className, label, buttonClass = "button small", disabled, title }: {
  button: ReactNode; children: (close: () => void) => ReactNode; align?: "left" | "right"; width?: number;
  className?: string; label: string; buttonClass?: string; disabled?: boolean; title?: string;
}) {
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  return (
    <>
      <button ref={setAnchor} type="button" className={classes(buttonClass, open && "active")} aria-expanded={open} aria-haspopup="dialog" aria-label={label} title={title} disabled={disabled} onClick={() => setOpen((now) => !now)}>
        {button}
      </button>
      {open && <Popover anchor={anchor} onClose={close} align={align} width={width} className={className} label={label}>{children(close)}</Popover>}
    </>
  );
}

const FOCUSABLE = 'button:not([disabled]),[href],input:not([disabled]),select,textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

export function Dialog({ title, onClose, children, width = 520, foot, center = true, hideHead }: {
  title: string; onClose: () => void; children: ReactNode; width?: number; foot?: ReactNode; center?: boolean; hideHead?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const heading = useId();
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const own = box.current;
    if (own && !own.contains(document.activeElement)) (own.querySelector<HTMLElement>("[autofocus]") ?? own.querySelector<HTMLElement>(`.dialog-body ${FOCUSABLE.split(",").join(",.dialog-body ")}`) ?? own).focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        close.current();
        return;
      }
      if (event.key !== "Tab" || !own) return;
      const items = [...own.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((item) => item.offsetParent !== null);
      const first = items[0];
      const last = items.at(-1);
      if (!first || !last) return;
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      before?.focus?.();
    };
  }, []);
  return createPortal(
    <div className={classes("backdrop", center && "center")} data-popover="" onPointerDown={(event) => event.target === event.currentTarget && close.current()}>
      <div ref={box} className="dialog" role="dialog" aria-modal="true" aria-labelledby={heading} tabIndex={-1} style={{ maxWidth: width }}>
        <div className={classes("dialog-head", hideHead && "visually-hidden")}>
          <h2 id={heading}>{title}</h2>
          <button type="button" className="icon-button" aria-label="닫기" onClick={() => close.current()}><Icon name="close" /></button>
        </div>
        <div className="dialog-body">{children}</div>
        {foot && <div className="dialog-foot">{foot}</div>}
      </div>
    </div>,
    document.body,
  );
}

interface Question { title: string; body?: ReactNode; yes: string; danger?: boolean; answer: (yes: boolean) => void }
const question = createStore<Question | null>(null);

/** 되돌릴 수 없는 일을 하기 전에 묻는다. */
export function confirmAction(options: Omit<Question, "answer">): Promise<boolean> {
  return new Promise((resolve) => {
    question.get()?.answer(false);
    question.set({
      ...options,
      answer: (yes) => {
        question.set(null);
        resolve(yes);
      },
    });
  });
}

export function ConfirmHost() {
  const now = useStore(question);
  if (!now) return null;
  return (
    <Dialog
      title={now.title} width={420} onClose={() => now.answer(false)}
      foot={<>
        <button type="button" className="button" onClick={() => now.answer(false)}>닫기</button>
        <button type="button" autoFocus className={classes("button", now.danger ? "danger" : "primary")} onClick={() => now.answer(true)}>{now.yes}</button>
      </>}
    >
      <div className="soft" style={{ lineHeight: 1.6 }}>{now.body}</div>
    </Dialog>
  );
}

/** ⓘ. 마우스를 올리거나 눌러서 읽는다. */
export function InfoTip({ children, label = "설명", icon = true }: { children: ReactNode; label?: string; icon?: ReactNode }) {
  const [anchor, setAnchor] = useState<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        ref={setAnchor} type="button" className="info-tip" aria-label={label}
        onPointerEnter={(event) => event.pointerType === "mouse" && setOpen(true)} onPointerLeave={(event) => event.pointerType === "mouse" && setOpen(false)}
        onClick={() => setOpen(true)} onBlur={() => setOpen(false)}
      >
        {icon === true ? <Icon name="info" size={15} /> : icon}
      </button>
      {open && <Popover anchor={anchor} onClose={() => setOpen(false)} className="tip" label={label}>{children}</Popover>}
    </>
  );
}

/** 숫자를 넣는 칸. 천 단위 쉼표를 보여 주고, 화살표 키와 −/+ 단추로 바꾼다. */
export function NumberField({ value, onChange, unit, placeholder, step, min = 0, max, digits = 0, label, disabled, buttons = true, small, inputRef, onEnter }: {
  value: number | null; onChange: (value: number | null) => void; unit?: string; placeholder?: string;
  step?: (value: number | null, direction: 1 | -1) => number; min?: number; max?: number; digits?: number; label: string;
  disabled?: boolean; buttons?: boolean; small?: boolean; inputRef?: Ref<HTMLInputElement>; onEnter?: () => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? (value === null ? "" : value.toLocaleString("ko-KR", { maximumFractionDigits: digits }));
  const clamp = (next: number) => Math.min(max ?? Infinity, Math.max(min, next));
  const move = (direction: 1 | -1) => {
    setDraft(null);
    onChange(clamp(step ? step(value, direction) : Number(((value ?? 0) + direction * 10 ** -digits).toFixed(digits))));
  };
  return (
    <div className={classes("number-field", small && "small", disabled && "disabled")}>
      <span className="number-box">
        <input
          ref={inputRef} aria-label={label} inputMode={digits ? "decimal" : "numeric"} disabled={disabled} placeholder={placeholder} value={shown}
          onChange={(event) => {
            const text = event.target.value.replace(/[^0-9.]/g, "");
            if (!text) {
              setDraft(null);
              onChange(null);
              return;
            }
            const parsed = Number(digits ? text : text.replace(/\./g, ""));
            if (!Number.isFinite(parsed)) return;
            setDraft(digits && /\.\d*$/.test(text) ? text : null);
            onChange(Math.min(max ?? Infinity, Number(parsed.toFixed(digits))));
          }}
          onBlur={() => {
            setDraft(null);
            if (value !== null && clamp(value) !== value) onChange(clamp(value));
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter") onEnter?.();
            if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
            event.preventDefault();
            move(event.key === "ArrowUp" ? 1 : -1);
          }}
        />
        {unit && <span className="unit">{unit}</span>}
      </span>
      {buttons && (
        <span className="number-steps">
          <button type="button" tabIndex={-1} aria-label={`${label} 줄이기`} disabled={disabled || (value !== null && value <= min)} onClick={() => move(-1)}><Icon name="minus" size={16} /></button>
          <button type="button" tabIndex={-1} aria-label={`${label} 늘리기`} disabled={disabled || (value !== null && max !== undefined && value >= max)} onClick={() => move(1)}><Icon name="plus" size={16} /></button>
        </span>
      )}
    </div>
  );
}

/** 끌어서 크기를 바꾸는 손잡이. 화살표 키로도 바꾼다. */
export function ResizeHandle({ direction, onDrag, onEnd, label }: {
  direction: "row" | "column"; onDrag: (delta: number) => void; onEnd?: () => void; label: string;
}) {
  const last = useRef<number | null>(null);
  const horizontal = direction === "row"; // 좌우로 나란한 칸의 너비를 바꾼다
  return (
    <div
      className={classes("resize-handle", direction)} role="separator" tabIndex={0} aria-label={label} aria-orientation={horizontal ? "vertical" : "horizontal"}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        last.current = horizontal ? event.clientX : event.clientY;
        event.preventDefault();
      }}
      onPointerMove={(event) => {
        if (last.current === null) return;
        const now = horizontal ? event.clientX : event.clientY;
        if (now !== last.current) onDrag(now - last.current);
        last.current = now;
      }}
      onPointerUp={() => {
        last.current = null;
        onEnd?.();
      }}
      onKeyDown={(event) => {
        const keys = horizontal ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"];
        const at = keys.indexOf(event.key);
        if (at < 0) return;
        event.preventDefault();
        onDrag(at === 0 ? -16 : 16);
        onEnd?.();
      }}
    >
      <span />
    </div>
  );
}

export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (checked: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} className="toggle" onClick={() => onChange(!checked)}>
      <span />
    </button>
  );
}

/** 하루나 며칠의 흐름을 보여 주는 작은 선. */
export function Sparkline({ values, width = 80, height = 26, tone, base }: { values: number[] | null | undefined; width?: number; height?: number; tone?: "up" | "down" | "flat"; base?: number | null }) {
  if (!values || values.length < 2) {
    return <svg width={width} height={height} aria-hidden="true"><path d={`M0 ${height / 2}H${width}`} stroke="var(--border-strong)" strokeDasharray="2 4" /></svg>;
  }
  const all = base === null || base === undefined ? values : [...values, base];
  const min = Math.min(...all);
  const max = Math.max(...all);
  const y = (value: number) => 2 + (1 - (value - min) / (max - min || 1)) * (height - 4);
  const path = values.map((value, index) => `${index ? "L" : "M"}${((index / (values.length - 1)) * width).toFixed(1)} ${y(value).toFixed(1)}`).join("");
  const color = tone ?? (values.at(-1)! > values[0] ? "up" : values.at(-1)! < values[0] ? "down" : "flat");
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true" preserveAspectRatio="none">
      {base !== null && base !== undefined && <path d={`M0 ${y(base).toFixed(1)}H${width}`} stroke="var(--border-strong)" strokeDasharray="2 3" vectorEffect="non-scaling-stroke" />}
      <path d={path} fill="none" stroke={`var(--${color === "flat" ? "muted" : color})`} strokeWidth="1.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function useOpen(initial = false): [boolean, () => void, () => void] {
  const [open, setOpen] = useState(initial);
  return [open, useCallback(() => setOpen(true), []), useCallback(() => setOpen(false), [])];
}

/** 요소의 크기. 칸의 폭에 따라 배치를 바꿀 때 쓴다. */
export function useSize<E extends HTMLElement>(): [ref: (element: E | null) => void, size: { width: number; height: number }] {
  const [element, setElement] = useState<E | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    if (!element) return;
    const read = () => setSize((now) => {
      const next = { width: element.clientWidth, height: element.clientHeight };
      return now.width === next.width && now.height === next.height ? now : next;
    });
    read();
    const observer = new ResizeObserver(read);
    observer.observe(element);
    return () => observer.disconnect();
  }, [element]);
  return [setElement, size];
}
