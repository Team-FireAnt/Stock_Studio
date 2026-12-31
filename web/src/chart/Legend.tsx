import type { Ref } from 'react';
import { NONE, num, pct } from '../format';
import { createSavedStore, useStore } from '../state/store';
import { cx, Icon } from '../ui';
import { CLOSE, HIGH, LOW, OPEN, VOLUME } from './bars';
import { LEGEND_AT } from './frame';
import s from './Legend.module.css';
import type { Model } from './model';
import { cssColor, type Color, type Layer, type Line } from './studies';
import { frameName } from './time';
import { useUi, type UiStore } from './ui';

interface LegendProps {
  /** 가격 칸의 범례. 이 높이만큼 봉을 내려 그린다 */
  ref: Ref<HTMLDivElement>;
  ui: UiStore;
  model: Model;
  name: string;
  compact: boolean;
  hideName: boolean;
  /** 가격 칸에 이름만 적는다. 지표의 값, 등락, 거래량을 적지 않는다 */
  brief: boolean;
}

/** 칸마다 왼쪽 위에 이름과 값을 적는다. 십자선이 놓인 봉, 디버거가 멈춘 봉, 마지막 봉 순으로 먼저 있는 것의 값이다. */
export function Legend({ ref, ui, model, name, compact, hideName, brief }: LegendProps) {
  const tops = useUi(ui, 'tops');
  const left = useUi(ui, 'left') + (compact ? 6 : LEGEND_AT.left);
  const right = useUi(ui, 'axisW') + 6;
  const small = useUi(ui, 'small');
  const crossed = useUi(ui, 'index');
  const pointed = crossed ?? model.cursor?.index;
  const index = pointed ?? model.bars.length - 1;
  return (
    // 값은 화면 낭독기용 요약에서 따로 읽어 주므로 줄마다 aria-hidden 을 둔다. 접고 펴는 버튼만 읽는다
    <div className={s.legend} data-compact={compact || undefined}>
      <div ref={ref} className={s.pane} style={{ top: compact ? 4 : LEGEND_AT.top, left, right }}>
        {compact ? (
          <>
            {!hideName && <SmallRow model={model} name={name} index={index} pointed={pointed !== undefined} />}
            {model.compare && <div aria-hidden className={s.row}><LayerKey layer={model.compare} index={index} /></div>}
          </>
        ) : (
          <>
            <PriceRow model={model} name={hideName ? null : name} index={index} brief={brief} />
            <Keys model={model} index={index} foldable={small} bare={brief} />
          </>
        )}
      </div>
      {compact && hideName && crossed !== null && (
        // 이름 줄이 없으면 십자선이 놓인 봉의 값을 적을 자리도 없다. 봉이 밀리지 않게 높이에 넣지 않고 오른쪽 위에 띄운다
        <div className={cx(s.pane, s.point)} style={{ top: 4, right }}><PointRow model={model} index={index} /></div>
      )}
      {model.bars.length > 0 && model.panes.slice(1).map((pane, i) => (
        <div key={pane.id} className={s.pane} style={{ top: (tops[i + 1] ?? 0) + 4, left, right }}>
          <div aria-hidden className={s.row}>
            {pane.layers.map((layer) => <LayerKey key={layer.id} layer={layer} index={index} />)}
          </div>
        </div>
      ))}
    </div>
  );
}

interface RowProps {
  model: Model;
  name: string;
  index: number;
}

function PriceRow({ model, name, index, brief }: Omit<RowProps, 'name'> & { name: string | null; brief: boolean }) {
  const bar = model.bars[index];
  const trade = model.tf === 'tick'; // 체결 하나에는 가격도 하나다
  return (
    <div aria-hidden className={s.row}>
      {name !== null && <strong className={s.name}>{name}</strong>}
      <span>{frameName(model.tf)}</span>
      {bar && (
        <>
          {!trade && (
            <>
              <span className={s.detail}>시<b>{num(bar[OPEN])}</b></span>
              <span className={s.detail}>고<b>{num(bar[HIGH])}</b></span>
              <span className={s.detail}>저<b>{num(bar[LOW])}</b></span>
            </>
          )}
          <span>{trade ? '체결가' : '종'}<b>{num(bar[CLOSE])}</b></span>
          {!brief && <Change model={model} index={index} won />}
          {!trade && <Within from={model.bars[index - 1]?.[CLOSE] ?? bar[OPEN]} close={bar[CLOSE]} />}
          {!brief && <span className={s.detail}>{trade ? '수량' : '거래량'}<b>{num(bar[VOLUME])}</b></span>}
        </>
      )}
    </div>
  );
}

/** 작은 차트의 한 줄. 마지막 가격은 축에 이미 있으므로, 봉을 짚었을 때만 봉 길이 자리에 그 봉의 가격을 적는다. */
function SmallRow({ model, name, index, pointed }: RowProps & { pointed: boolean }) {
  const bar = model.bars[index];
  return (
    <div aria-hidden className={s.row}>
      <strong className={s.name}>{name}</strong>
      <span>{pointed && bar ? <b>{num(bar[CLOSE])}</b> : frameName(model.tf)}</span>
      <Change model={model} index={index} />
    </div>
  );
}

function PointRow({ model, index }: { model: Model; index: number }) {
  const bar = model.bars[index];
  return bar && <div aria-hidden className={s.row}><span><b>{num(bar[CLOSE])}</b></span><Change model={model} index={index} /></div>;
}

/** 그 봉 하나가 오르내린 정도: 바로 앞 봉의 종가에서 이 봉의 종가까지. 앞 봉이 없으면 시가에서 센다. 분봉의 Change 는 전일 종가와 견준 것이라 따로 적는다 */
function Within({ from, close }: { from: number; close: number }) {
  if (!from) return null;
  const change = close - from;
  return (
    <span className={s.detail}>
      봉<span className={`${s.within} ${change > 0 ? s.up : change < 0 ? s.down : s.flat}`}>{pct((change / from) * 100)}</span>
    </span>
  );
}

/** 견주는 앞의 종가와의 차이. 분봉이면 전일 종가다 */
function Change({ model, index, won = false }: { model: Model; index: number; won?: boolean }) {
  const close = model.bars[index]?.[CLOSE];
  const base = model.base[index];
  if (close === undefined || !base) return null;
  const change = close - base;
  return (
    <span className={change > 0 ? s.up : change < 0 ? s.down : s.flat}>
      {won && <span className={s.detail}>{`${change > 0 ? '+' : change < 0 ? '−' : ''}${num(Math.abs(change))} `}</span>}
      {pct((change / base) * 100)}
    </span>
  );
}

/** 작은 차트에서 이름표를 펴 두었는지. 이 브라우저에 남는다 */
const unfolded = createSavedStore('stock-studio.chart.legend', false, (v): v is boolean => typeof v === 'boolean');

/** 봉 위에 겹쳐 그린 선과 표시의 이름표. 작은 차트에서는 접어 두고 버튼으로 편다 */
function Keys({ model, index, foldable, bare }: { model: Model; index: number; foldable: boolean; bare: boolean }) {
  const open = useStore(unfolded);
  const [price] = model.panes;
  const marks = unique(model.marks);
  const bands = unique(model.bands);
  const studies = price!.layers.length + (model.compare ? 1 : 0);
  const count = studies + model.levels.length + marks.length + bands.length;
  if (!count) return null;
  const rows = (
    <div aria-hidden className={s.row}>
      {price!.layers.map((layer) => <LayerKey key={layer.id} layer={layer} index={index} bare={bare} />)}
      {model.compare && <LayerKey layer={{ ...model.compare, label: `${model.compare.label} (왼쪽 축)` }} index={index} bare={bare} />}
      {model.levels.map((l) => (
        <span key={l.id}><i className={s.dash} style={tint(l.color)} />{l.name}</span>
      ))}
      {bands.map((b) => <span key={b.name + b.color}><i className={s.band} style={tint(b.color)} />{b.name}</span>)}
      {marks.map((m) => <span key={m.name + m.color}><i className={s.dot} style={tint(m.color)} />{m.name}</span>)}
    </div>
  );
  if (!foldable) return rows;
  return (
    <>
      <button type="button" className={s.fold} aria-expanded={open} onClick={() => unfolded.set(!open)}>
        {`${count === studies ? '지표' : '표시'} ${count}개`}
        <Icon name={open ? 'chevron-up' : 'chevron-down'} size={14} />
      </button>
      {open && rows}
    </>
  );
}

function LayerKey({ layer, index, bare = false }: { layer: Layer; index: number; bare?: boolean }) {
  const show = (line: Line) => {
    if (bare) return null;
    const v = line.values[index];
    return <b>{v === undefined || Number.isNaN(v) ? NONE : layer.text(v)}</b>;
  };
  const sample = (line: Line) =>
    line.look !== 'volume' && <i className={line.look === 'dash' ? s.dash : line.look === 'bars' ? s.band : s.line} style={tint(line.color)} />;
  const [first] = layer.lines;
  if (layer.lines.length === 1) return <span>{sample(first!)}{layer.label}{show(first!)}</span>;
  return (
    <span>
      {layer.label}
      {layer.lines.map((line) => (
        <span key={line.name} className={s.part}>{sample(line)}{line.name}{show(line)}</span>
      ))}
    </span>
  );
}

const tint = (color: Color) => ({ color: cssColor(color) });

/** 같은 이름의 표시가 수백 개여도 이름표는 하나다. */
function unique<T extends { name: string; color: Color }>(items: T[]): T[] {
  return [...new Map(items.map((x) => [x.name + x.color, x])).values()];
}
