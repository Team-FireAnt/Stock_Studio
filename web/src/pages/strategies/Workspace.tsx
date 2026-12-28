import { useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import type { Strategy } from '../../api/types';
import type { CodeEditorHandle } from '../../editor/CodeEditor';
import { isBlank } from '../../editor/cards';
import { useCompile } from '../../editor/useCompile';
import { useStore } from '../../state/store';
import { Splitter } from '../../ui';
import { Chat } from './Chat';
import { ask, chatOf, justChanged } from './talk';
import { Charts } from './Charts';
import type { StrategyFile } from './file';
import { INITIAL, LIMITS, layout, setLayout, useLayout, useRoomForTwo, type Mode, type Tab } from './layout';
import { Rules } from './Rules';
import { Side } from './Side';
import styles from './Strategies.module.css';
import { usePreview } from './usePreview';
import { useChartSymbol, useStocks } from './useStocks';

export interface WorkspaceProps {
  file: StrategyFile;
  /** 목록에서 지워졌으면 없다 */
  row: Strategy | undefined;
  /** 전략 화면 전체의 너비(px) */
  width: number;
  mode: Mode;
  tab: Tab;
  onTab: (tab: Tab) => void;
}

/** 전략 하나를 고치는 자리: 위에 차트, 아래에 규칙, 오른쪽에 AI 대화 */
export function Workspace({ file, row, width, mode, tab, onTab }: WorkspaceProps) {
  const { now: source } = useStore(file.state);
  const [symbol, setSymbol] = useChartSymbol();
  const compile = useCompile(source, symbol);
  const { result, stale } = compile;
  const stocks = useStocks(result);
  const passes = result?.ok === true && !isBlank(source); // 고쳐서 다시 검사하는 동안에는 앞의 결과다
  const run = usePreview(passes && !stale ? source : null, symbol);
  const changed = justChanged(useStore(chatOf(file.key)), source);

  const showCharts = useLayout('charts');
  const showChat = useLayout('chat');
  const chartsH = useLayout('chartsH');
  const narrow = mode === 'narrow';
  const two = useRoomForTwo(width, mode);

  /** 마우스가 가리키는 카드의 줄, 차트 이름표의 줄, 그리고 코드에서 커서가 있는 줄 */
  const [card, setCard] = useState<number | null>(null);
  const [drawn, setDrawn] = useState<number | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const editor = useRef<CodeEditorHandle>(null);

  /** 코드의 그 줄로 간다. 카드만 보고 있었으면 코드를 함께 편다 */
  function goTo(line: number) {
    flushSync(() => {
      onTab('strategy');
      if (layout.get().view === 'cards') setLayout({ view: narrow ? 'code' : 'both' });
    });
    editor.current?.goTo(line);
  }
  /** 카드 아래에서 고른 문장을 대화로 보낸다 */
  function send(text: string) {
    onTab('chat');
    setLayout({ chat: true });
    void ask(file, text, symbol);
  }

  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.defaultPrevented || !(e.metaKey || e.ctrlKey) || e.altKey) return;
      const letter = e.key.toLowerCase();
      if (letter === 's') void file.save();
      else if (letter !== 'z' || (e.target as Element).closest('input, textarea, [contenteditable], dialog')) return;
      else if (e.shiftKey) file.redo();
      else file.undo();
      e.preventDefault();
    }
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [file]);

  return (
    <>
      <div className={styles.middle} hidden={narrow && tab !== 'strategy'}>
        {(showCharts || narrow) && (
          <>
            <section aria-label="차트" className={styles.panel} style={narrow ? undefined : { flex: `0 0 ${chartsH}%` }}>
              <Charts
                {...{ source, compile, stocks, run, two }} small={width < 480} onChartSymbol={setSymbol}
                onLine={goTo} onHoverLine={setDrawn} activeLine={card ?? cursor}
              />
            </section>
            {narrow ? (
              <i className={styles.gap} />
            ) : (
              <Splitter
                label="차트 칸의 높이" axis="y" percent value={chartsH} limits={LIMITS.chartsH}
                onChange={(next) => setLayout({ chartsH: next })} onReset={() => setLayout({ chartsH: INITIAL.chartsH })}
              />
            )}
          </>
        )}
        <section aria-label="규칙" className={styles.panel}>
          <Rules
            {...{ file, row, source, compile, editor, changed }}
            cardLine={drawn ?? cursor} codeLine={card ?? drawn} onCardLine={setCard} onCodeLine={setCursor}
            onLine={goTo} onAsk={send}
          />
        </section>
      </div>
      <Side of="chatW" label="AI 대화" after narrow={narrow} shown={narrow ? tab === 'chat' : showChat}>
        <Chat {...{ file, symbol, passes }} onLine={goTo} />
      </Side>
    </>
  );
}
