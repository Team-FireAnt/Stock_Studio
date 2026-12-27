import type { WidthOf } from './layout';

let pen: CanvasRenderingContext2D | null = null;

/** 화면에 쓰는 글꼴로 글자의 폭을 잰다. 그리기 전에 상자의 높이를 정하는 데 쓴다 */
export const textWidth: WidthOf = (text, px, weight) => {
  pen ??= document.createElement('canvas').getContext('2d')!;
  pen.font = `${weight} ${px}px ${getComputedStyle(document.body).fontFamily}`;
  return pen.measureText(text).width;
};
