import { createSavedStore } from '../../state/store';
import { FIRST, isBoard, isSavedList, type Board, type Saved } from './board';

/** 지금 화면의 배치. 다른 화면에 다녀오거나 새로 고쳐도 그대로다 */
export const board = createSavedStore<Board>('stock-studio.charts.board', FIRST, isBoard);

/** 이름을 붙여 저장한 배치들. 이 브라우저에만 있다 */
export const layouts = createSavedStore<readonly Saved[]>('stock-studio.charts.layouts', [], isSavedList);
