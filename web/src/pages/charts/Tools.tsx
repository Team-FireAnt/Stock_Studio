import { useState } from 'react';
import type { Strategy } from '../../api/types';
import { StudyMenu, type Study } from '../../chart';
import { FramePicker } from '../../parts/FramePicker';
import { useStore } from '../../state/store';
import { toast, toastError } from '../../state/toast';
import { Button, cx, IconButton, Menu, Popover, Segmented, TextField, type MenuItem } from '../../ui';
import { filled, gridOf, keep, sameBoard, SHAPES, sharedTf, shownIn, withTf, type Board, type Shape } from './board';
import { presetsFor, type Preset } from './presets';
import { board as store, layouts } from './store';
import styles from './Tools.module.css';

export interface ToolsProps {
  board: Board;
  studies: Study[];
  onStudies: (next: Study[]) => void;
  strategies: readonly Strategy[] | undefined;
}

/** 모든 칸에 함께 쓰는 것들 */
export function Tools({ board, studies, onStudies, strategies }: ToolsProps) {
  return (
    <div role="toolbar" aria-label="멀티차트 도구" className={styles.tools}>
      <Segmented
        label="칸 나누기" size="s" className={styles.tight} value={board.shape}
        onChange={(shape) => store.set((was) => ({ ...was, shape }))}
        options={(Object.keys(SHAPES) as Shape[]).map((value) => ({ value, label: <Glyph shape={value} /> }))}
      />
      <FramePicker label="모든 칸의 단위" value={sharedTf(board)} onChange={(tf) => store.set((was) => withTf(was, tf))} />
      <Button
        size="s" icon="crosshair" aria-pressed={board.sync} className={styles.toggle}
        data-tip="십자선의 시각과 보는 구간을 모든 칸이 함께 움직여요. 구간은 단위가 같은 칸끼리 맞춰요"
        onClick={() => store.set((was) => ({ ...was, sync: !was.sync }))}
      >
        <span className={styles.word}>함께 움직이기</span>
      </Button>
      <StudyMenu studies={studies} onChange={onStudies} />
      <OverlayMenu picked={board.overlay} strategies={strategies} />
      <span className={styles.end}>
        <Fill board={board} />
        <Layouts board={board} />
      </span>
    </div>
  );
}

/** 칸을 나눈 모양을 그대로 줄인 그림 */
function Glyph({ shape }: { shape: Shape }) {
  const { cols, rows, tall, count, label } = gridOf(shape);
  const [w, h] = [18 / cols, 14 / rows];
  return (
    <>
      <svg aria-hidden width="20" height="16" className={styles.glyph}>
        {Array.from({ length: count }, (_, i) => {
          const at = tall && i > 0 ? i * cols - 1 : i; // 첫 칸이 왼쪽 줄을 다 쓰면 나머지는 오른쪽 줄에 선다
          return (
            <rect
              key={i} x={1 + (at % cols) * w + 0.75} y={1 + Math.floor(at / cols) * h + 0.75} rx="1"
              width={w - 1.5} height={(tall && i === 0 ? 14 : h) - 1.5}
            />
          );
        })}
      </svg>
      <span className="sr-only">{label}</span>
    </>
  );
}

/** 전략이 그리는 선과 표시를 모든 칸에 겹친다. 매매 규칙은 빼고 그린다 */
function OverlayMenu({ picked, strategies = [] }: { picked: number | null; strategies: ToolsProps['strategies'] }) {
  const current = strategies.find((s) => s.id === picked);
  const choose = (overlay: number | null) => store.set((was) => ({ ...was, overlay }));
  const items: MenuItem[] = strategies.map((s) => ({
    label: s.name, checked: s.id === picked, disabled: !s.ok, onSelect: () => choose(s.id),
    hint: s.ok ? (s.chart_only ? '차트만 그려요' : '그리는 부분만') : '오류가 있어요',
  }));
  return (
    <Menu
      label="코드 겹쳐 그리기"
      trigger={(p) => (
        <Button
          {...p} size="s" icon="code" aria-pressed={current !== undefined} className={cx(styles.toggle, styles.code)}
        >
          <span className="ellipsis">{current?.name ?? '코드 겹쳐 그리기'}</span>
        </Button>
      )}
      items={[
        { label: '겹치지 않기', checked: current === undefined, onSelect: () => choose(null) },
        'line',
        ...(items.length ? items : [{ label: '아직 만든 전략이 없어요', disabled: true, onSelect: () => {} }]),
      ]}
    />
  );
}

/** 칸을 한꺼번에 채운다. 되돌릴 수 있게 앞의 배치를 알림에 남긴다 */
function Fill({ board }: { board: Board }) {
  const [busy, setBusy] = useState(false);
  async function fill({ label, read, empty }: Preset) {
    setBusy(true);
    try {
      const stocks = await read();
      if (!stocks.length) return toast(empty);
      const before = store.get();
      store.set((was) => filled(was, stocks));
      toast({ text: `칸을 채웠어요: ${label}`, action: { label: '되돌리기', onClick: () => store.set(before) } });
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(false);
    }
  }
  const presets = presetsFor(shownIn(board).find((c) => c !== null)?.stock);
  return (
    <Menu
      label="칸 채우기" align="end"
      trigger={(p) => <Button {...p} size="s" busy={busy}>칸 채우기</Button>}
      items={presets.map((preset) => ({ label: preset.label, onSelect: () => void fill(preset) }))}
    />
  );
}

/** 이름을 붙여 저장한 배치 */
function Layouts({ board }: { board: Board }) {
  const list = useStore(layouts);
  const current = list.find((s) => sameBoard(s.board, board));
  return (
    <Popover
      label="저장한 배치" align="end" className={styles.layouts}
      firstFocus={(panel) => (list.length ? null : panel.querySelector('input'))}
      trigger={(p) => (
        <Button {...p} size="s">
          <span className="ellipsis">{current ? `배치: ${current.name}` : '배치 저장'}</span>
        </Button>
      )}
    >
      {(close) => (
        <>
          {list.length > 0 && (
            <ul aria-label="저장한 배치">
              {list.map((s) => (
                <SavedRow
                  key={s.name} name={s.name} about={aboutOf(s.board)} here={s === current}
                  onOpen={() => {
                    close();
                    store.set(s.board);
                  }}
                />
              ))}
            </ul>
          )}
          <SaveForm board={board} taken={list.map((s) => s.name)} onDone={close} />
        </>
      )}
    </Popover>
  );
}

const aboutOf = (board: Board) => {
  const names = shownIn(board).flatMap((c) => c?.stock.name ?? []);
  const more = names.length > 3 ? ` 외 ${names.length - 3}` : '';
  return `${gridOf(board.shape).label} · ${names.slice(0, 3).join(', ')}${more}`;
};

function SavedRow({ name, about, here, onOpen }: { name: string; about: string; here: boolean; onOpen: () => void }) {
  const [asking, setAsking] = useState(false);
  const remove = () => layouts.set((was) => was.filter((s) => s.name !== name));
  if (asking)
    return (
      <li className={styles.asking}>
        <p>‘{name}’ 배치를 지울까요?</p>
        <Button size="s" kind="danger" autoFocus onClick={remove}>지우기</Button>
        <Button size="s" onClick={() => setAsking(false)}>취소</Button>
      </li>
    );
  return (
    <li className={styles.saved}>
      <button type="button" aria-current={here || undefined} onClick={onOpen}>
        <b>{name}</b>
        <small className="ellipsis">{about}</small>
      </button>
      <IconButton icon="trash" size="s" label={`‘${name}’ 지우기`} onClick={() => setAsking(true)} />
    </li>
  );
}

function SaveForm({ board, taken, onDone }: { board: Board; taken: readonly string[]; onDone: () => void }) {
  const [text, setText] = useState('');
  const name = text.trim();
  const again = taken.includes(name);
  return (
    <form
      className={styles.save}
      onSubmit={(e) => {
        e.preventDefault();
        if (!name) return;
        layouts.set((was) => keep(was, { name, board }));
        toast(`‘${name}’ 배치를 저장했어요`);
        onDone();
      }}
    >
      <TextField
        label="지금 배치 저장" size="s" placeholder="예: 반도체" maxLength={20} value={text} onChange={setText}
        hint={again ? '같은 이름의 배치를 지금 것으로 바꿔요' : '이 브라우저에만 저장돼요'}
      />
      <Button type="submit" size="s" kind="primary" disabled={!name}>{again ? '바꿔 저장' : '저장'}</Button>
    </form>
  );
}
