import { Fragment, useCallback, useMemo, useRef, useState, type ReactNode } from "react";
import { useStore, type Store } from "@/lib/store";
import { addPanel, checkLayout, MIN_ROW, movePanel, nudgePanel, panelsIn, removePanel, shiftSizes, type DropSide, type PanelLayout } from "./panelLayout";
import { Icon } from "./Icon";
import { classes, ResizeHandle } from "./ui";

export interface PanelInfo { title: string; render: () => ReactNode; least?: number }
export type PanelWidth = "wide" | "middle" | "narrow";
export type SavedLayouts<Id extends string> = Partial<Record<PanelWidth, PanelLayout<Id>>>;

/** 화면 폭마다 따로 저장하는 배치(FE-STOCK-02). 저장한 것이 없거나 맞지 않으면 처음 배치다. */
export function usePanelLayout<Id extends string>(store: Store<SavedLayouts<Id>>, width: PanelWidth, defaults: Record<PanelWidth, PanelLayout<Id>>, known: readonly Id[]) {
  const saved = useStore(store)[width];
  const layout = useMemo(() => checkLayout(saved, known) ?? defaults[width], [saved, known, defaults, width]);
  const save = useCallback((next: PanelLayout<Id> | undefined) => store.set((now) => ({ ...now, [width]: next })), [store, width]);
  return { layout, save };
}

/** 패널을 편집하는 동안 위에 두는 줄. 뺀 패널을 다시 넣는다. */
export function PanelEditor<Id extends string>({ layout, onLayout, panels, onDone }: {
  layout: PanelLayout<Id>; onLayout: (next: PanelLayout<Id> | undefined) => void; panels: Record<Id, PanelInfo>; onDone: () => void;
}) {
  const missing = (Object.keys(panels) as Id[]).filter((id) => !panelsIn(layout).includes(id));
  return (
    <div className="card panel-editor">
      <span className="muted">패널을 끌어서 옮기거나 화살표로 옮겨요. 사이의 손잡이로 크기를 바꿔요.</span>
      <span className="grow" />
      {missing.map((id) => <button key={id} type="button" className="chip small" onClick={() => onLayout(addPanel(layout, id))}><Icon name="plus" size={14} /> {panels[id].title}</button>)}
      <button type="button" className="button small" onClick={() => onLayout(undefined)}>처음 배치로</button>
      <button type="button" className="button small primary" onClick={onDone}>편집 끝내기</button>
    </div>
  );
}

/** 옮기고, 빼고, 크기를 바꾸는 패널들. 종목 화면과 디버거가 함께 쓴다(FE-STOCK-02). */
export function PanelGrid<Id extends string>({ layout, onLayout, panels, editing, height, fixed }: {
  layout: PanelLayout<Id>; onLayout: (next: PanelLayout<Id>) => void; panels: Record<Id, PanelInfo>;
  editing: boolean; height: number; fixed?: Id[];
}) {
  const [drop, setDrop] = useState<{ id: Id; side: DropSide } | null>(null);
  const [dragging, setDragging] = useState<Id | null>(null);
  const grid = useRef<HTMLDivElement>(null);

  // 손잡이로 옮기는 동안에는 이 안에서만 바꾸고, 놓을 때 저장한다.
  const [draft, setDraft] = useState<PanelLayout<Id> | null>(null);
  const live = useRef<PanelLayout<Id> | null>(null);
  const shown = draft ?? layout;
  const change = (next: PanelLayout<Id>) => {
    live.current = next;
    setDraft(next);
  };
  const settle = () => {
    if (live.current) onLayout(live.current);
    live.current = null;
    setDraft(null);
  };
  const now = () => live.current ?? layout;

  const resizeColumns = (row: number, index: number, delta: number) => {
    const width = grid.current?.clientWidth ?? 1000;
    change(now().map((item, at) => {
      if (at !== row) return item;
      const sizes = shiftSizes(item.columns.map((column) => column.size), index, delta, width, 200);
      return { ...item, columns: item.columns.map((column, order) => ({ ...column, size: sizes[order] })) };
    }));
  };
  const resizePanels = (row: number, column: number, index: number, delta: number, total: number) => {
    change(now().map((item, at) => (at !== row ? item : {
      ...item,
      columns: item.columns.map((other, order) => {
        if (order !== column) return other;
        const sizes = shiftSizes(other.panels.map((panel) => panel.size), index, delta, total, 130);
        return { ...other, panels: other.panels.map((panel, place) => ({ ...panel, size: sizes[place] })) };
      }),
    })));
  };
  const heightOf = (row: PanelLayout<Id>[number]) => {
    const tallest = Math.max(...row.columns.map((column) => column.panels.reduce((sum, panel) => sum + (panels[panel.id].least ?? 260), 0)));
    return row.height ?? Math.max(height, tallest);
  };
  const resizeRow = (row: number, delta: number) => change(now().map((item, at) => (at === row ? { ...item, height: Math.max(MIN_ROW, heightOf(item) + delta) } : item)));

  return (
    <div ref={grid} className={classes("panel-grid", editing && "editing")}>
      {shown.map((row, rowIndex) => {
        const rowHeight = heightOf(row);
        return (
          <Fragment key={row.columns.map((column) => column.panels.map((panel) => panel.id).join("+")).join("|")}>
            <div className="panel-row" style={{ height: rowHeight }}>
              {row.columns.map((column, columnIndex) => (
                <Fragment key={column.panels.map((panel) => panel.id).join("+")}>
                  {columnIndex > 0 && <ResizeHandle direction="row" label="칸의 너비 바꾸기" onDrag={(delta) => resizeColumns(rowIndex, columnIndex - 1, delta)} onEnd={settle} />}
                  <div className="panel-column" style={{ flexGrow: column.size }}>
                    {column.panels.map((panel, index) => {
                      const info = panels[panel.id];
                      return (
                        <Fragment key={panel.id}>
                          {index > 0 && <ResizeHandle direction="column" label="칸의 높이 바꾸기" onDrag={(delta) => resizePanels(rowIndex, columnIndex, index - 1, delta, rowHeight)} onEnd={settle} />}
                          <section
                            className={classes("card panel", `panel-${panel.id}`, dragging === panel.id && "dragging", drop?.id === panel.id && `drop-${drop.side}`)} style={{ flexGrow: panel.size }} aria-label={info.title}
                            onDragOver={(event) => {
                              if (!dragging || dragging === panel.id) return;
                              event.preventDefault();
                              const box = event.currentTarget.getBoundingClientRect();
                              const x = (event.clientX - box.left) / box.width;
                              const y = (event.clientY - box.top) / box.height;
                              const side: DropSide = x < 0.22 ? "left" : x > 0.78 ? "right" : y < 0.5 ? "top" : "bottom";
                              setDrop((before) => (before?.id === panel.id && before.side === side ? before : { id: panel.id, side }));
                            }}
                            onDrop={(event) => {
                              event.preventDefault();
                              if (dragging && drop) onLayout(movePanel(layout, dragging, drop.id, drop.side));
                              setDrop(null);
                              setDragging(null);
                            }}
                          >
                            {info.render()}
                            {editing && (
                              <div
                                className="panel-cover" draggable
                                onDragStart={(event) => {
                                  event.dataTransfer.effectAllowed = "move";
                                  event.dataTransfer.setData("text/plain", panel.id);
                                  setDragging(panel.id);
                                }}
                                onDragEnd={() => {
                                  setDragging(null);
                                  setDrop(null);
                                }}
                              >
                                <strong><Icon name="drag" size={18} /> {info.title}</strong>
                                <span className="panel-moves">
                                  {([["left", "왼쪽으로"], ["top", "위로"], ["bottom", "아래로"], ["right", "오른쪽으로"]] as const).map(([side, label]) => (
                                    <button key={side} type="button" className="icon-button" aria-label={`${info.title} ${label}`} onClick={() => onLayout(nudgePanel(layout, panel.id, side))}><Icon name={side === "top" ? "up" : side === "bottom" ? "down" : side} size={18} /></button>
                                  ))}
                                  {!fixed?.includes(panel.id) && <button type="button" className="icon-button" aria-label={`${info.title} 빼기`} onClick={() => onLayout(removePanel(layout, panel.id))}><Icon name="close" size={18} /></button>}
                                </span>
                              </div>
                            )}
                          </section>
                        </Fragment>
                      );
                    })}
                  </div>
                </Fragment>
              ))}
            </div>
            <ResizeHandle direction="column" label="줄의 높이 바꾸기" onDrag={(delta) => resizeRow(rowIndex, delta)} onEnd={settle} />
          </Fragment>
        );
      })}
    </div>
  );
}
