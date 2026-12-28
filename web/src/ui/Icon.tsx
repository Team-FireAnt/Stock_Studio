import type { ReactNode } from 'react';

/*
 * 아이콘 한 벌. 모두 20×20 칸에 1.6 두께의 선으로 그린다. 색은 글자색을 따라간다.
 * 속을 채우는 모양에는 solid 를 붙인다.
 */
const solid = { fill: 'currentColor', stroke: 'none' };
const dot = (x: number, y: number, r = 1.15) => <circle key={`${x},${y}`} cx={x} cy={y} r={r} {...solid} />;
const ring = (x: number, y: number, r: number) => <circle key={`${x},${y}`} cx={x} cy={y} r={r} />;
const STAR = 'M10 2.9l2.2 4.45 4.9.71-3.55 3.46.84 4.88L10 14.1l-4.39 2.3.84-4.88L2.9 8.06l4.9-.71Z';
const FRAME = <rect x="3.5" y="3.5" width="13" height="13" rx="2" />;

const ICONS = {
  // ---- 어디서나 ----
  search: <>{ring(9, 9, 5.25)}<path d="M13 13l3.75 3.75" /></>,
  bell: (
    <>
      <path d="M5.5 8.5a4.5 4.5 0 0 1 9 0c0 3.2.9 4.5 1.75 5.25H3.75C4.6 13 5.5 11.7 5.5 8.5Z" />
      <path d="M8.3 16.25a1.8 1.8 0 0 0 3.4 0" />
    </>
  ),
  star: <path d={STAR} />,
  'star-fill': <path d={STAR} fill="currentColor" />,
  sun: (
    <>
      {ring(10, 10, 3.25)}
      <path d="M10 2.75v1.5M10 15.75v1.5M2.75 10h1.5M15.75 10h1.5" />
      <path d="M4.87 4.87l1.06 1.06M14.07 14.07l1.06 1.06M4.87 15.13l1.06-1.06M14.07 5.93l1.06-1.06" />
    </>
  ),
  moon: <path d="M16.4 11.8A6.75 6.75 0 0 1 8.2 3.6a6.75 6.75 0 1 0 8.2 8.2Z" />,
  close: <path d="M5.5 5.5l9 9M14.5 5.5l-9 9" />,
  plus: <path d="M10 4.5v11M4.5 10h11" />,
  minus: <path d="M4.5 10h11" />,
  check: <path d="M4.5 10.5l3.75 3.75 7.25-8.5" />,
  more: <>{[4.75, 10, 15.25].map((x) => dot(x, 10, 1.35))}</>,
  drag: <>{[5, 10, 15].flatMap((y) => [dot(7.5, y), dot(12.5, y)])}</>,
  settings: (
    <>
      <path d="M3.5 6.25h6.75M14.75 6.25h1.75M3.5 13.75h1.75M9.75 13.75h6.75" />
      {ring(12.5, 6.25, 2.1)}
      {ring(7.5, 13.75, 2.1)}
    </>
  ),
  filter: <path d="M3.5 5.5h13M6 10h8M8.5 14.5h3" />,
  refresh: <path d="M16.25 10a6.25 6.25 0 1 1-1.83-4.42l1.83 1.82M16.25 3.6v3.8h-3.8" />,
  clock: <>{ring(10, 10, 6.75)}<path d="M10 6.1V10l2.6 1.7" /></>,
  calendar: (
    <>
      <rect x="3.5" y="4.75" width="13" height="11.75" rx="1.75" />
      <path d="M3.5 8.5h13M7 3v3M13 3v3" />
    </>
  ),
  lock: (
    <>
      <rect x="4.5" y="9" width="11" height="7.5" rx="1.75" />
      <path d="M7 9V6.75a3 3 0 0 1 6 0V9" />
    </>
  ),
  eye: (
    <>
      <path d="M2.75 10S5.4 5.25 10 5.25 17.25 10 17.25 10 14.6 14.75 10 14.75 2.75 10 2.75 10Z" />
      {ring(10, 10, 2.1)}
    </>
  ),
  'eye-off': (
    <>
      <path d="M8.2 5.45A7 7 0 0 1 10 5.25c4.6 0 7.25 4.75 7.25 4.75a12.6 12.6 0 0 1-1.95 2.5" />
      <path d="M12.9 14.1a6.6 6.6 0 0 1-2.9.65C5.4 14.75 2.75 10 2.75 10a12.7 12.7 0 0 1 3.1-3.5" />
      <path d="M3.75 3.75l12.5 12.5" />
    </>
  ),

  // ---- 방향 ----
  'chevron-up': <path d="M5 12.25l5-5 5 5" />,
  'chevron-down': <path d="M5 7.75l5 5 5-5" />,
  'chevron-left': <path d="M12.25 5l-5 5 5 5" />,
  'chevron-right': <path d="M7.75 5l5 5-5 5" />,
  'arrow-left': <path d="M16 10H4.25M9 5l-5 5 5 5" />,
  'arrow-right': <path d="M4 10h11.75M11 5l5 5-5 5" />,

  // ---- 재생과 디버거 ----
  play: (
    <path {...solid} d="M6 4.75v10.5a.75.75 0 0 0 1.15.63l8.2-5.25a.75.75 0 0 0 0-1.26l-8.2-5.25A.75.75 0 0 0 6 4.75" />
  ),
  pause: (
    <>
      <rect {...solid} x="5" y="4.25" width="3.5" height="11.5" rx="1" />
      <rect {...solid} x="11.5" y="4.25" width="3.5" height="11.5" rx="1" />
    </>
  ),
  stop: <rect {...solid} x="4.75" y="4.75" width="10.5" height="10.5" rx="1.75" />,
  'step-back': (
    <>
      <path {...solid} d="M15.5 5.1v9.8a.6.6 0 0 1-.94.5l-7-4.9a.6.6 0 0 1 0-1l7-4.9a.6.6 0 0 1 .94.5Z" />
      <path d="M4.75 4.75v10.5" />
    </>
  ),
  'step-forward': (
    <>
      <path {...solid} d="M4.5 5.1v9.8a.6.6 0 0 0 .94.5l7-4.9a.6.6 0 0 0 0-1l-7-4.9a.6.6 0 0 0-.94.5Z" />
      <path d="M15.25 4.75v10.5" />
    </>
  ),
  'fast-forward': (
    <>
      <path {...solid} d="M3 5.6v8.8a.6.6 0 0 0 .95.49l6-4.4a.6.6 0 0 0 0-.98l-6-4.4A.6.6 0 0 0 3 5.6Z" />
      <path {...solid} d="M10.6 5.6v8.8a.6.6 0 0 0 .95.49l6-4.4a.6.6 0 0 0 0-.98l-6-4.4a.6.6 0 0 0-.95.49Z" />
    </>
  ),

  // ---- 차트 ----
  chart: <path d="M3.5 3.5v13h13M6.75 12.25l2.75-3.5 2.5 2 4-5.25" />,
  candle: (
    <>
      <path d="M6.5 3v2.5M6.5 12.75v3M13.5 4.5V8M13.5 14v3" />
      <rect x="4.5" y="5.5" width="4" height="7.25" rx=".9" />
      <rect x="11.5" y="8" width="4" height="6" rx=".9" fill="currentColor" />
    </>
  ),
  line: <path d="M2.75 13.75L7 8.5l3.5 3 6.75-7" />,
  crosshair: <><path d="M10 2.75v4.5M10 12.75v4.5M2.75 10h4.5M12.75 10h4.5" />{dot(10, 10)}</>,
  'trend-line': <>{ring(4.75, 15.25, 1.75)}{ring(15.25, 4.75, 1.75)}<path d="M6 14l8-8" /></>,
  'horizontal-line': <><path d="M2.75 10h5.5M11.75 10h5.5" />{ring(10, 10, 1.75)}</>,
  rectangle: <><path d="M6 5.25h9.25v7.5M14 14.75H4.75v-7.5" />{ring(4.75, 5.25, 1.4)}{ring(15.25, 14.75, 1.4)}</>,
  text: <path d="M4.5 6.5v-2h11v2M10 4.5v11M8 15.5h4" />,
  measure: (
    <>
      <path d="M3.1 13.3L13.3 3.1l3.6 3.6L6.7 16.9Z" />
      <path d="M6.2 10.2l1.7 1.7M8.7 7.7l2.4 2.4M11.2 5.2l1.7 1.7" />
    </>
  ),
  eraser: (
    <>
      <path d="M4.1 12.2l7.2-7.2a1.4 1.4 0 0 1 2 0l2.7 2.7a1.4 1.4 0 0 1 0 2l-6.2 6.2H7.1l-3-3a.5.5 0 0 1 0-.7Z" />
      <path d="M7.9 8.4l4.7 4.7M9.8 15.9h6.7" />
    </>
  ),
  undo: <><path d="M7.25 4.5L3.75 8l3.5 3.5" /><path d="M4 8h7.5a4 4 0 0 1 0 8H8" /></>,
  redo: <><path d="M12.75 4.5l3.5 3.5-3.5 3.5" /><path d="M16 8H8.5a4 4 0 0 0 0 8H12" /></>,
  magnet: (
    <>
      <path d="M4.75 3.75v6.5a5.25 5.25 0 0 0 10.5 0v-6.5H12v6.5a2 2 0 0 1-4 0v-6.5Z" />
      <path d="M4.75 7.25H8M12 7.25h3.25" />
    </>
  ),
  expand: <path d="M12 3.75h4.25V8M8 16.25H3.75V12M16 4l-4.6 4.6M4 16l4.6-4.6" />,
  'layout-1': FRAME,
  'layout-2': <>{FRAME}<path d="M10 3.5v13" /></>,
  'layout-2-rows': <>{FRAME}<path d="M3.5 10h13" /></>,
  'layout-3': <>{FRAME}<path d="M10 3.5v13M10 10h6.5" /></>,
  'layout-4': <>{FRAME}<path d="M10 3.5v13M3.5 10h13" /></>,
  'layout-6': <>{FRAME}<path d="M7.85 3.5v13M12.15 3.5v13M3.5 10h13" /></>,

  // ---- 전략 ----
  list: <><path d="M7.25 5.5h9.25M7.25 10h9.25M7.25 14.5h9.25" />{[5.5, 10, 14.5].map((y) => dot(4, y))}</>,
  code: <path d="M6.75 5.75L2.75 10l4 4.25M13.25 5.75l4 4.25-4 4.25M11.4 4.25l-2.8 11.5" />,
  cards: (
    <>
      <rect x="3.25" y="3.75" width="13.5" height="5.25" rx="1.6" />
      <rect x="3.25" y="11" width="13.5" height="5.25" rx="1.6" />
    </>
  ),
  chat: (
    <>
      <path
        d="M15.25 14H10l-3.5 2.75V14H4.75C3.78 14 3 13.22 3 12.25V5.5c0-.97.78-1.75 1.75-1.75h10.5
        c.97 0 1.75.78 1.75 1.75v6.75c0 .97-.78 1.75-1.75 1.75Z"
      />
      {[7, 10, 13].map((x) => dot(x, 8.9, 0.95))}
    </>
  ),
  send: <path d="M16.75 3.25L3.4 7.9a.45.45 0 0 0-.02.84L8.9 11.1l2.36 5.52a.45.45 0 0 0 .84-.02ZM16.5 3.5l-7.4 7.4" />,
  graph: (
    <>
      <path d="M8.35 8.45L5.5 5.9M11.7 8.5l2.85-2.35M8.4 11.65L6 14.2M11.75 11.5l2.4 2.4" />
      {ring(10, 10, 2.35)}
      {ring(4.4, 4.9, 1.5)}
      {ring(15.7, 5.2, 1.5)}
      {ring(4.9, 15.3, 1.5)}
      {ring(15.2, 15, 1.5)}
    </>
  ),
  book: (
    <>
      <path d="M10 5.75C8.5 4.6 6.25 4 3.25 4v10.75c3 0 5.25.6 6.75 1.75V5.75Z" />
      <path d="M10 5.75C11.5 4.6 13.75 4 16.75 4v10.75c-3 0-5.25.6-6.75 1.75" />
    </>
  ),

  // ---- 문서와 파일 ----
  document: (
    <>
      <path d="M15.5 7.25V15c0 .97-.78 1.75-1.75 1.75h-7.5c-.97 0-1.75-.78-1.75-1.75V5c0-.97.78-1.75 1.75-1.75h5.25Z" />
      <path d="M11.5 3.25v4h4M7.5 10.5h5M7.5 13.5h3.5" />
    </>
  ),
  database: (
    <>
      <ellipse cx="10" cy="5.5" rx="6" ry="2.25" />
      <path d="M4 5.5v9c0 1.24 2.69 2.25 6 2.25s6-1.01 6-2.25v-9M4 10c0 1.24 2.69 2.25 6 2.25s6-1.01 6-2.25" />
    </>
  ),
  copy: (
    <>
      <rect x="7" y="7" width="9.5" height="9.5" rx="1.75" />
      <path d="M4.75 13A1.75 1.75 0 0 1 3 11.25v-6.5C3 3.78 3.78 3 4.75 3h6.5C12.22 3 13 3.78 13 4.75" />
    </>
  ),
  download: <path d="M10 3.5v9M6.25 9L10 12.75 13.75 9M3.75 16.25h12.5" />,
  share: (
    <>
      <path d="M10 12V3.5M6.75 6.4L10 3.25l3.25 3.15" />
      <path d="M6.25 9h-.5C4.78 9 4 9.78 4 10.75v4c0 .97.78 1.75 1.75 1.75h4.25" />
      <path d="M13.75 9h.5c.97 0 1.75.78 1.75 1.75v4c0 .97-.78 1.75-1.75 1.75H10" />
    </>
  ),
  external: (
    <>
      <path d="M11.5 3.75h4.75V8.5M16 4l-6.5 6.5" />
      <path d="M8.5 4.75h-3c-.97 0-1.75.78-1.75 1.75v8c0 .97.78 1.75 1.75 1.75h8c.97 0 1.75-.78 1.75-1.75v-3" />
    </>
  ),
  pencil: (
    <>
      <path d="M12.35 4.4a1.6 1.6 0 0 1 2.26 0l.99.99a1.6 1.6 0 0 1 0 2.26l-8.1 8.1-3.75.5.5-3.75Z" />
      <path d="M11 5.75L14.25 9" />
    </>
  ),
  trash: (
    <>
      <path d="M3.75 5.75h12.5M7.75 5.5V4.25c0-.41.34-.75.75-.75h3c.41 0 .75.34.75.75V5.5M8.4 9v4.25M11.6 9v4.25" />
      <path d="M5.25 5.75l.7 9.35a1.5 1.5 0 0 0 1.5 1.4h5.1a1.5 1.5 0 0 0 1.5-1.4l.7-9.35" />
    </>
  ),

  // ---- 상태 ----
  info: <>{ring(10, 10, 6.75)}<path d="M10 9.4v4" />{dot(10, 6.75, 0.95)}</>,
  warning: (
    <>
      <path d="M9.36 3.9L2.9 15.1a.75.75 0 0 0 .65 1.15h12.9a.75.75 0 0 0 .65-1.15L10.64 3.9a.75.75 0 0 0-1.28 0Z" />
      <path d="M10 8.1v3.7" />
      {dot(10, 13.9, 0.95)}
    </>
  ),
  shield: (
    <>
      <path d="M10 2.9l5.75 2.1v4.6c0 3.7-2.4 6.2-5.75 7.5-3.35-1.3-5.75-3.8-5.75-7.5V5Z" />
      <path d="M7.3 9.9l1.95 1.95 3.45-3.9" />
    </>
  ),
  wallet: (
    <>
      <path d="M14.25 8V6.25c0-.97-.78-1.75-1.75-1.75H5a1.75 1.75 0 0 0 0 3.5h10c.83 0 1.5.67 1.5 1.5v5.25" />
      <path d="M16.5 14.75c0 .83-.67 1.5-1.5 1.5H5c-.97 0-1.75-.78-1.75-1.75V6.25" />
      {dot(13.4, 12.1)}
    </>
  ),
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof ICONS;

export interface IconProps {
  name: IconName;
  size?: number;
  /** 뜻이 있는 아이콘이면 적는다. 옆에 같은 뜻의 글자가 있으면 비워 둔다 */
  label?: string;
  className?: string;
}

export function Icon({ name, size = 20, label, className }: IconProps) {
  return (
    <svg
      width={size} height={size} viewBox="0 0 20 20" className={className} style={{ flex: 'none' }}
      fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round"
      role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true}
    >
      {ICONS[name]}
    </svg>
  );
}
