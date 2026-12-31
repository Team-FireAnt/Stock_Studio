import type { ReactNode } from "react";

const PATHS = {
  search: <><circle cx="8.5" cy="8.5" r="5" /><path d="m12.3 12.3 4 4" /></>,
  bell: <><path d="M5.2 8.4a4.8 4.8 0 0 1 9.6 0c0 4 1.5 5.2 1.5 5.2H3.7s1.5-1.2 1.5-5.2" /><path d="M8.4 16.4a1.9 1.9 0 0 0 3.2 0" /></>,
  sun: <><circle cx="10" cy="10" r="3.2" /><path d="M10 2.6v1.6M10 15.8v1.6M2.6 10h1.6M15.8 10h1.6M4.8 4.8l1.1 1.1M14.1 14.1l1.1 1.1M4.8 15.2l1.1-1.1M14.1 5.9l1.1-1.1" /></>,
  moon: <path d="M16.6 11.6A7 7 0 0 1 8.4 3.4a7 7 0 1 0 8.2 8.2Z" />,
  star: <path d="m10 3 2.1 4.4 4.8.6-3.5 3.3.9 4.8L10 13.7l-4.3 2.4.9-4.8L3.1 8l4.8-.6z" />,
  wallet: <><path d="M3.4 6.2v8.2a1.8 1.8 0 0 0 1.8 1.8h9.6a1.8 1.8 0 0 0 1.8-1.8V8.6a1.8 1.8 0 0 0-1.8-1.8H4.6a1.5 1.5 0 0 1 0-3h9.2" /><path d="M13.4 11.5h.1" /></>,
  clock: <><circle cx="10" cy="10" r="6.8" /><path d="M10 6.2V10l2.5 1.6" /></>,
  plus: <path d="M10 4.5v11M4.5 10h11" />,
  minus: <path d="M4.5 10h11" />,
  close: <path d="m5.2 5.2 9.6 9.6M14.8 5.2l-9.6 9.6" />,
  down: <path d="m5.5 8 4.5 4.5L14.5 8" />,
  up: <path d="m5.5 12 4.5-4.5L14.5 12" />,
  left: <path d="M12 5.5 7.5 10l4.5 4.5" />,
  right: <path d="M8 5.5 12.5 10 8 14.5" />,
  back: <path d="M16 10H4.5M9 5.2 4.2 10 9 14.8" />,
  crosshair: <><path d="M10 3.2v4M10 12.8v4M3.2 10h4M12.8 10h4" /><path d="M10 10h.01" /></>,
  trend: <><path d="m6 14 8-8" /><circle cx="4.7" cy="15.3" r="1.7" /><circle cx="15.3" cy="4.7" r="1.7" /></>,
  hline: <><path d="M3 10h5.2M11.8 10H17" /><circle cx="10" cy="10" r="1.8" /></>,
  rect: <><path d="M5.8 4.4h8.4M5.8 15.6h8.4M4.4 5.8v8.4M15.6 5.8v8.4" /><circle cx="4.4" cy="4.4" r="1.4" /><circle cx="15.6" cy="15.6" r="1.4" /></>,
  text: <path d="M4.6 6V4.6h10.8V6M10 4.6v10.8M7.8 15.4h4.4" />,
  ruler: <><path d="M3.2 12.6 12.6 3.2l4.2 4.2-9.4 9.4z" /><path d="m6 9.8 1.6 1.6M8.6 7.2l1.6 1.6M11.2 4.6l1.6 1.6" /></>,
  eraser: <><path d="m3.6 11.4 7.2-7.2a1.4 1.4 0 0 1 2 0l3 3a1.4 1.4 0 0 1 0 2l-6.6 6.6H6.4l-2.8-2.8a1.2 1.2 0 0 1 0-1.6Z" /><path d="m7.4 7.6 5 5M9.6 15.8h7" /></>,
  undo: <><path d="M7.4 4.6 3.8 8.2l3.6 3.6" /><path d="M4 8.2h8a4.2 4.2 0 0 1 0 8.4H8" /></>,
  redo: <><path d="m12.6 4.6 3.6 3.6-3.6 3.6" /><path d="M16 8.2H8a4.2 4.2 0 0 0 0 8.4h4" /></>,
  candle: <><path d="M6.4 3.6v2.2M6.4 12.4v3.8M13.6 3v3.6M13.6 13.4v2.8" /><rect x="4.4" y="5.8" width="4" height="6.6" rx=".8" /><rect x="11.6" y="6.6" width="4" height="6.8" rx=".8" fill="currentColor" /></>,
  line: <path d="m3.4 13.6 4-5 3.4 3 5.8-7" />,
  area: <><path d="m3.4 12.4 4-4.4 3.4 2.6 5.8-6" /><path d="M3.4 12.4v4h13.2v-12" opacity=".5" /></>,
  layout: <><rect x="3.4" y="3.4" width="13.2" height="13.2" rx="2.2" /><path d="M10 3.4v13.2M10 10h6.6" /></>,
  pencil: <><path d="m4 16 .7-3L13 4.7a1.6 1.6 0 0 1 2.3 2.3L7 15.3z" /><path d="m11.8 6 2.2 2.2" /></>,
  copy: <><rect x="7.2" y="7.2" width="9" height="9" rx="1.8" /><path d="M12.8 7V5.4a1.6 1.6 0 0 0-1.6-1.6H5.4a1.6 1.6 0 0 0-1.6 1.6v5.8a1.6 1.6 0 0 0 1.6 1.6H7" /></>,
  trash: <><path d="M4 5.8h12M8 5.6V4.2h4v1.4M5.4 5.8l.7 9.6a1.2 1.2 0 0 0 1.2 1.1h5.4a1.2 1.2 0 0 0 1.2-1.1l.7-9.6" /></>,
  info: <><circle cx="10" cy="10" r="6.6" /><path d="M10 9.4v3.8M10 6.9h.01" /></>,
  external: <><path d="M11.4 3.8h4.8v4.8M16 4l-6.6 6.6" /><path d="M14 11.8v3a1.4 1.4 0 0 1-1.4 1.4H5.2a1.4 1.4 0 0 1-1.4-1.4V7.4A1.4 1.4 0 0 1 5.2 6h3" /></>,
  refresh: <><path d="M16 8.2a6.4 6.4 0 0 0-11.6-1.6M4 11.8a6.4 6.4 0 0 0 11.6 1.6" /><path d="M4.2 3.6v3.2h3.2M15.8 16.4v-3.2h-3.2" /></>,
  play: <path d="M6.6 4.4v11.2L15.4 10z" fill="currentColor" />,
  pause: <path d="M7 4.8v10.4M13 4.8v10.4" strokeWidth="2.4" />,
  check: <path d="m4.6 10.6 3.6 3.6 7.2-8.2" />,
  filter: <path d="M3.4 5.4h13.2M5.8 10h8.4M8.2 14.6h3.6" />,
  more: <path d="M4.8 10h.01M10 10h.01M15.2 10h.01" strokeWidth="2.6" />,
  drag: <path d="M7.4 5.2h.01M12.6 5.2h.01M7.4 10h.01M12.6 10h.01M7.4 14.8h.01M12.6 14.8h.01" strokeWidth="2.2" />,
  send: <path d="M10 16V4.4M5.2 9 10 4.2 14.8 9" />,
  user: <><circle cx="10" cy="7" r="3" /><path d="M4.2 16.4a5.9 5.9 0 0 1 11.6 0" /></>,
  logout: <><path d="M8.2 3.8H5.4A1.6 1.6 0 0 0 3.8 5.4v9.2a1.6 1.6 0 0 0 1.6 1.6h2.8" /><path d="M8.4 10h8M13.2 6.6l3.4 3.4-3.4 3.4" /></>,
  heart: <path d="M10 16.2S3.6 12.6 3.6 8.1A3.4 3.4 0 0 1 10 6.4a3.4 3.4 0 0 1 6.4 1.7c0 4.5-6.4 8.1-6.4 8.1Z" />,
  comment: <path d="M4 4.6h12a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-5l-3.6 2.8v-2.8H4a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1Z" />,
  share: <><circle cx="14.6" cy="4.8" r="1.9" /><circle cx="5.4" cy="10" r="1.9" /><circle cx="14.6" cy="15.2" r="1.9" /><path d="m7.1 9 5.8-3.2M7.1 11l5.8 3.2" /></>,
  chat: <path d="M10 3.8c3.9 0 6.8 2.4 6.8 5.6S13.9 15 10 15c-.7 0-1.4-.1-2-.3l-3.4 1.6.6-2.9c-1.3-1-2-2.4-2-4 0-3.2 2.9-5.6 6.8-5.6Z" />,
  chart: <path d="M3.6 3.6v12.8h12.8M6.8 12.6l3-4 2.4 2.2 3.6-5" />,
  code: <path d="m7 6-4 4 4 4M13 6l4 4-4 4" />,
  warn: <><path d="M10 3.6 17 16H3z" /><path d="M10 8.4v3.4M10 13.8h.01" /></>,
  link: <><path d="M8.4 11.6 11.6 8.4" /><path d="m9 6 1.6-1.6a3.5 3.5 0 0 1 5 5L14 11M11 14l-1.6 1.6a3.5 3.5 0 0 1-5-5L6 9" /></>,
  list: <path d="M7.4 5.4h9M7.4 10h9M7.4 14.6h9M3.8 5.4h.01M3.8 10h.01M3.8 14.6h.01" />,
  graph: <><circle cx="10" cy="10" r="2.4" /><circle cx="4.6" cy="5" r="1.6" /><circle cx="15.6" cy="6" r="1.6" /><circle cx="14.6" cy="15.4" r="1.6" /><path d="m5.8 6.1 2.4 2.2M14.3 6.9l-2.2 1.7M13.7 14l-2.2-2.3" /></>,
  lock: <><rect x="4.6" y="8.8" width="10.8" height="7.4" rx="1.6" /><path d="M7 8.6V6.8a3 3 0 0 1 6 0v1.8" /></>,
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 20, fill = "none" }: { name: IconName; size?: number; fill?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill={fill} stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {PATHS[name]}
    </svg>
  );
}

export function Logo() {
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
      <rect width="28" height="28" rx="8" fill="var(--inverse)" />
      <g fill="none" stroke="var(--inverse-text)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M8.6 10.2 4.8 14l3.8 3.8M19.4 10.2l3.8 3.8-3.8 3.8" />
        <path d="M14 6.4v15.2" />
      </g>
      <rect x="11.9" y="9.8" width="4.2" height="8.4" rx="1.2" fill="var(--inverse-text)" />
    </svg>
  );
}
