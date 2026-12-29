import { useCallback, useSyncExternalStore, type KeyboardEvent, type ReactNode } from 'react';
import { cx, Icon } from '../ui';
import type { Tool } from './shapes';
import { shapeStore } from './shapeStore';
import s from './Toolbar.module.css';
import { useUi, type UiStore } from './ui';

/** 공용 아이콘에 없는 것. 같은 칸과 같은 두께로 그린다 */
const Glyph = ({ path }: { path: string }) => (
  <svg
    width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden
    stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"
  >
    <path d={path} />
  </svg>
);

const TOOLS: { tool: Tool; label: string; icon: ReactNode }[] = [
  { tool: 'cursor', label: '커서', icon: <Icon name="crosshair" /> },
  { tool: 'trend', label: '추세선', icon: <Icon name="trend-line" /> },
  { tool: 'hline', label: '가로선', icon: <Icon name="horizontal-line" /> },
  { tool: 'rect', label: '네모', icon: <Icon name="rectangle" /> },
  { tool: 'text', label: '글자', icon: <Glyph path="M4.75 6.5V4.5h10.5v2M10 4.5v11M8 15.5h4" /> },
  { tool: 'measure', label: '재기', icon: <Glyph path="M3.1 13.3L13.3 3.1l3.6 3.6L6.7 16.9ZM6.2 10.2l1.7 1.7M8.7 7.7l2.4 2.4M11.2 5.2l1.7 1.7" /> },
  { tool: 'eraser', label: '지우개', icon: <Icon name="eraser" /> },
];

/** 차트 왼쪽의 그리기 도구. Tab 으로 한 번에 들어오고 안에서는 위아래 화살표로 옮긴다. */
export function Toolbar({ symbol, ui, onTool }: { symbol: string; ui: UiStore; onTool: (tool: Tool) => void }) {
  const tool = useUi(ui, 'tool');
  const canUndo = useSyncExternalStore(useCallback((f) => shapeStore.subscribe(symbol, f), [symbol]), () => shapeStore.canUndo(symbol));
  const move = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const buttons = [...e.currentTarget.querySelectorAll('button')];
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
    buttons.at((at + (e.key === 'ArrowDown' ? 1 : -1)) % buttons.length)?.focus();
  };
  return (
    <div className={s.bar} role="toolbar" aria-label="그리기 도구" aria-orientation="vertical" onKeyDown={move}>
      {TOOLS.map((t) => (
        <button
          key={t.tool} type="button" className={s.tool} data-tip={t.label} aria-label={t.label} aria-pressed={t.tool === tool}
          tabIndex={t.tool === tool ? 0 : -1} onClick={() => onTool(t.tool)}
        >
          {t.icon}
        </button>
      ))}
      <button
        type="button" className={cx(s.tool, s.undo)} data-tip="되돌리기" aria-label="되돌리기" tabIndex={-1}
        aria-disabled={!canUndo || undefined} // disabled 로 막으면 모두 되돌렸을 때 초점을 잃는다
        onClick={() => canUndo && shapeStore.undo(symbol)}
      >
        <Icon name="undo" />
      </button>
    </div>
  );
}
