import { createSavedStore } from '../../state/store';
import { isFilters, type Filters } from './view';

/** 이름을 붙여 둔 조건 */
export interface SavedFilters {
  name: string;
  filters: Filters;
}

function isSaved(v: unknown): v is SavedFilters {
  if (typeof v !== 'object' || v === null) return false;
  const { name, filters } = v as Partial<SavedFilters>;
  return typeof name === 'string' && isFilters(filters);
}

/** 이 브라우저에 저장한 조건들. 저장한 순서대로 */
export const savedFilters = createSavedStore<SavedFilters[]>(
  'stock-studio.home.filters', [], (v): v is SavedFilters[] => Array.isArray(v) && v.every(isSaved),
);
export const saveFilters = (next: SavedFilters) => savedFilters.set((list) => [...list, next]);
export const dropFilters = (name: string) => savedFilters.set((list) => list.filter((s) => s.name !== name));
