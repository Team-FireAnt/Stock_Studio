import { num, pct, won } from '../format';
import { CLOSE, HIGH, LOW, OPEN, shownTime, VOLUME } from './bars';
import type { Model } from './model';
import { barTime, beforeName, frameName } from './time';

/** 그림을 볼 수 없는 사람에게 읽어 줄 글 */

const change = (model: Model, index: number) => {
  const base = model.base[index];
  return base ? `, ${beforeName(model.tf)}보다 ${pct((model.bars[index]![CLOSE] / base - 1) * 100)}` : '';
};

/** "한미반도체 1분봉 차트, 마지막 가격 164,500원, 전날보다 +2.30%". 멈춰 있으면 멈춘 봉의 가격이다 */
export function chartLabel(model: Model, name: string): string {
  const bar = model.bars[model.now];
  const title = `${name} ${frameName(model.tf)} 차트`;
  const which = model.cursor ? '멈춘 봉의 가격' : '마지막 가격';
  return bar ? `${title}, ${which} ${won(bar[CLOSE])}${change(model, model.now)}` : `${title}, 봉 없음`;
}

/** 봉 하나를 한 줄로 */
export function describeBar(model: Model, index: number): string {
  const bar = model.bars[index];
  if (!bar) return '';
  const deals = model.deals.filter((d) => d.index === index);
  const prices = `시가 ${num(bar[OPEN])}, 고가 ${num(bar[HIGH])}, 저가 ${num(bar[LOW])}, 종가 ${num(bar[CLOSE])}`;
  const trade = model.tf === 'tick'; // 체결 하나에는 가격도 하나다
  return [
    barTime(shownTime(bar, model.tf), model.tf),
    `${trade ? `체결가 ${num(bar[CLOSE])}` : prices}${change(model, index)}`,
    `${trade ? '수량' : '거래량'} ${num(bar[VOLUME])}`,
    ...deals.map((d) => `${d.side === 'buy' ? '매수' : '매도'} ${won(d.price)}`),
  ].join(', ');
}

export function summarize(model: Model): string {
  const { bars, panes, deals, tf } = model;
  if (!bars.length) return '';
  const low = bars.reduce((least, b) => Math.min(least, b[LOW]), Infinity);
  const values = panes.flatMap((p) => p.layers).flatMap((layer) => {
    const v = layer.lines.length === 1 ? layer.lines[0]!.values[model.now] : undefined;
    return v === undefined || Number.isNaN(v) ? [] : [`${layer.label} ${layer.text(v)}`];
  });
  const buys = deals.filter((d) => d.side === 'buy').length;
  const [thing, count] = tf === 'tick' ? ['체결', '건'] : ['봉', '개'];
  return [
    `${barTime(shownTime(bars[0]!, tf), tf)}부터 ${barTime(shownTime(bars.at(-1)!, tf), tf)}까지 ${thing} ${num(bars.length)}${count}.`,
    `가장 높은 가격 ${won(model.highest)}, 가장 낮은 가격 ${won(low)}.`,
    values.length ? `${model.cursor ? '멈춘' : '마지막'} ${thing}의 지표: ${values.join(', ')}.` : '',
    deals.length ? `매수 ${buys}번, 매도 ${deals.length - buys}번.` : '',
    `왼쪽과 오른쪽 화살표로 ${thing}을 하나씩 읽고, 더하기와 빼기로 확대하고 줄여요. End를 누르면 맨 끝으로 가요.`,
  ].filter(Boolean).join(' ');
}
