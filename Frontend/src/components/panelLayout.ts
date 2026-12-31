// 종목 화면과 디버거의 패널 배치. 줄 안에 기둥이 있고 기둥 안에 패널이 쌓인다.

export interface PanelSpot<Id extends string = string> { id: Id; size: number }
export interface PanelColumn<Id extends string = string> { size: number; panels: PanelSpot<Id>[] }
export interface PanelRow<Id extends string = string> {
  /** 줄의 높이(px). null이면 남은 자리를 다 쓴다. */
  height: number | null;
  columns: PanelColumn<Id>[];
}
export type PanelLayout<Id extends string = string> = PanelRow<Id>[];
export type DropSide = "top" | "bottom" | "left" | "right";

export const MAX_COLUMNS = 4;
export const MIN_ROW = 260;

interface Place { row: number; column: number; index: number }

export function placeOf<Id extends string>(layout: PanelLayout<Id>, id: Id): Place | null {
  for (const [row, { columns }] of layout.entries()) {
    for (const [column, { panels }] of columns.entries()) {
      const index = panels.findIndex((panel) => panel.id === id);
      if (index >= 0) return { row, column, index };
    }
  }
  return null;
}

export const panelsIn = <Id extends string>(layout: PanelLayout<Id>): Id[] =>
  layout.flatMap((row) => row.columns.flatMap((column) => column.panels.map((panel) => panel.id)));

const copy = <Id extends string>(layout: PanelLayout<Id>): PanelLayout<Id> =>
  layout.map((row) => ({ ...row, columns: row.columns.map((column) => ({ ...column, panels: column.panels.map((panel) => ({ ...panel })) })) }));

/** 빈 기둥과 빈 줄을 없앤다. */
const tidy = <Id extends string>(layout: PanelLayout<Id>): PanelLayout<Id> =>
  layout.map((row) => ({ ...row, columns: row.columns.filter((column) => column.panels.length > 0) })).filter((row) => row.columns.length > 0);

export function removePanel<Id extends string>(layout: PanelLayout<Id>, id: Id): PanelLayout<Id> {
  return tidy(layout.map((row) => ({ ...row, columns: row.columns.map((column) => ({ ...column, panels: column.panels.filter((panel) => panel.id !== id) })) })));
}

export function movePanel<Id extends string>(layout: PanelLayout<Id>, id: Id, target: Id, side: DropSide): PanelLayout<Id> {
  if (id === target) return layout;
  const next = copy(layout);
  const from = placeOf(next, id);
  const moving = from ? next[from.row].columns[from.column].panels.splice(from.index, 1)[0] : { id, size: 1 };
  const to = placeOf(next, target);
  if (!to) return layout;
  const row = next[to.row];
  if (side === "top" || side === "bottom") {
    row.columns[to.column].panels.splice(to.index + (side === "bottom" ? 1 : 0), 0, moving);
  } else {
    // 옮기고 나면 비는 기둥은 세지 않는다.
    if (row.columns.filter((column) => column.panels.length > 0).length >= MAX_COLUMNS) return layout;
    const size = row.columns.reduce((sum, column) => sum + column.size, 0) / row.columns.length;
    row.columns.splice(to.column + (side === "right" ? 1 : 0), 0, { size, panels: [{ ...moving, size: 1 }] });
  }
  return tidy(next);
}

/** 새 패널은 마지막 줄에서 패널이 가장 적은 기둥 아래에 놓는다. */
export function addPanel<Id extends string>(layout: PanelLayout<Id>, id: Id): PanelLayout<Id> {
  if (placeOf(layout, id)) return layout;
  if (layout.length === 0) return [{ height: null, columns: [{ size: 1, panels: [{ id, size: 1 }] }] }];
  const next = copy(layout);
  const columns = next.at(-1)!.columns;
  const column = columns.reduce((best, item) => (item.panels.length < best.panels.length ? item : best));
  column.panels.push({ id, size: column.panels.reduce((sum, panel) => sum + panel.size, 0) / column.panels.length });
  return next;
}

/** 화살표로 한 칸 옮긴다. 갈 곳이 없으면 그대로다. */
export function nudgePanel<Id extends string>(layout: PanelLayout<Id>, id: Id, side: DropSide): PanelLayout<Id> {
  const at = placeOf(layout, id);
  if (!at) return layout;
  const { columns } = layout[at.row];
  const { panels } = columns[at.column];
  if (side === "top" || side === "bottom") {
    const step = side === "top" ? -1 : 1;
    const beside = panels[at.index + step];
    if (beside) return movePanel(layout, id, beside.id, side);
    const row = layout[at.row + step];
    const column = row?.columns[Math.min(at.column, row.columns.length - 1)];
    const target = side === "top" ? column?.panels.at(-1) : column?.panels[0];
    return target ? movePanel(layout, id, target.id, side === "top" ? "bottom" : "top") : layout;
  }
  const column = columns[at.column + (side === "left" ? -1 : 1)];
  if (column) {
    const target = column.panels[Math.min(at.index, column.panels.length - 1)];
    return movePanel(layout, id, target.id, at.index < column.panels.length ? "top" : "bottom");
  }
  // 끝이면 새 기둥으로 나간다. 혼자 있던 기둥이면 달라질 것이 없다.
  if (panels.length === 1) return layout;
  const other = panels.find((panel) => panel.id !== id)!;
  return movePanel(layout, id, other.id, side);
}

/** 이웃한 두 칸의 비율을 `delta`만큼 옮긴다. 둘 다 `least`보다 작아지지 않는다. */
export function shiftSizes(sizes: number[], index: number, delta: number, total: number, least: number): number[] {
  const sum = sizes.reduce((all, size) => all + size, 0);
  const unit = sum / total;
  const both = sizes[index] + sizes[index + 1];
  const min = Math.min(least * unit, both / 2);
  const first = Math.min(both - min, Math.max(min, sizes[index] + delta * unit));
  return sizes.map((size, at) => (at === index ? first : at === index + 1 ? both - first : size));
}

/** 저장해 둔 배치가 지금의 패널과 맞는지 본다. 모르는 패널은 빼고, 겹친 것은 하나만 둔다. */
export function checkLayout<Id extends string>(saved: unknown, known: readonly Id[]): PanelLayout<Id> | null {
  if (!Array.isArray(saved)) return null;
  const seen = new Set<string>();
  try {
    const next = tidy((saved as PanelLayout<Id>).map((row) => ({
      height: typeof row.height === "number" && row.height >= MIN_ROW ? row.height : null,
      columns: row.columns.slice(0, MAX_COLUMNS).map((column) => ({
        size: column.size > 0 ? column.size : 1,
        panels: column.panels.filter((panel) => known.includes(panel.id) && !seen.has(panel.id) && seen.add(panel.id)).map((panel) => ({ id: panel.id, size: panel.size > 0 ? panel.size : 1 })),
      })),
    })));
    return next.length ? next : null;
  } catch {
    return null; // 옛 모양으로 저장된 것
  }
}
