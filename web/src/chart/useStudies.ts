import { createSavedStore, useStore, type Store } from '../state/store';
import { defaultStudies, LINE_COLORS, STUDIES, type ColorName, type Study } from './studies';

function isStudy(v: unknown): v is Study {
  const s = v as Partial<Study> | null;
  return typeof s?.id === 'string' && typeof s.kind === 'string' && s.kind in STUDIES && LINE_COLORS.includes(s.color as ColorName)
    && STUDIES[s.kind].params.every((p) => Number.isFinite(s.params?.[p.key]));
}
const isList = (v: unknown): v is Study[] => Array.isArray(v) && v.every(isStudy);

const stores = new Map<string, Store<Study[]>>();

/** 켜 둔 지표. 이름(place)마다 이 브라우저에 따로 기억한다. 처음에는 이동평균 5·20·60 과 거래량이 켜져 있다. */
export function useStudies(place: string): [Study[], (next: Study[]) => void] {
  let store = stores.get(place);
  if (!store) stores.set(place, (store = createSavedStore(`stock-studio.studies.${place}`, defaultStudies(), isList)));
  return [useStore(store), store.set];
}
