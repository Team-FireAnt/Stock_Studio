/**
 * 목록의 스크롤을 얼마나 옮겨야 start~end 가 보이는지. 이미 다 보이면 0 이다. 옮길 때는 옆에 more 만큼 남겨 이웃이 있는 것을 알린다.
 * 목록보다 긴 것은 앞부분을 보여 준다. 좌표는 모두 같은 기준에서 잰 px 다.
 */
export function shiftToShow(start: number, end: number, from: number, to: number, more = 0): number {
  if (start < from || end - start > to - from) return start - from - more;
  return end > to ? Math.min(end - to + more, start - from) : 0;
}

/** 옆으로 스크롤되는 목록에서 item 이 보이게 한다. scrollIntoView 와 달리 화면 전체는 움직이지 않는다 */
export function showInRow(list: Element, item: Element) {
  const [box, own] = [list.getBoundingClientRect(), item.getBoundingClientRect()];
  list.scrollLeft += shiftToShow(own.left, own.right, box.left, box.right, 32);
}

const scrolls = (e: Element) =>
  e.scrollHeight > e.clientHeight && /auto|scroll/.test(getComputedStyle(e).overflowY);

/** 위아래로 스크롤되는 가장 가까운 조상 안에서 item 이 보이게 한다. 그런 조상이 없으면 아무 일도 하지 않는다 */
export function showInColumn(item: Element) {
  let list = item.parentElement;
  while (list && !scrolls(list)) list = list.parentElement;
  if (!list || list === document.documentElement || list === document.body) return;
  const [box, own] = [list.getBoundingClientRect(), item.getBoundingClientRect()];
  list.scrollTop += shiftToShow(own.top, own.bottom, box.top, box.bottom, 16);
}
