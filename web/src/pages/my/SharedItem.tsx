import { Suspense, useState } from 'react';
import { useNavigate } from 'react-router';
import { api } from '../../api/client';
import type { Card, GalleryItem } from '../../api/types';
import { ConditionCards } from '../../editor/ConditionCards';
import { useCompile } from '../../editor/useCompile';
import { mdhm } from '../../format';
import { lazyFile } from '../../shell/lazyFile';
import { chartName } from '../../state/names';
import { create } from '../../state/strategies';
import { toast } from '../../state/toast';
import { Button, Dialog, Icon, Panel, Segmented, Skeleton } from '../../ui';
import styles from './SharedItem.module.css';
import { SharedPreview } from './SharedPreview';
import { useAction } from './useAction';

const CodeEditor = lazyFile(async () => ({ default: (await import('../../editor/CodeEditor')).CodeEditor }));

/** 코드가 종목을 정하지 않아서 차트에 띄운 종목을 따라가는지. 정한 코드의 종목 카드에는 종목 이름이 따로 있다 */
function followsChart(cards: readonly Card[]) {
  const stocks = cards.filter((c) => c.section === 'stocks');
  return stocks.length > 0 && stocks.every((c) => c.parts.every((p) => typeof p === 'string'));
}

export interface SharedItemProps {
  item: GalleryItem;
  /** 종목을 정하지 않은 코드를 그려 볼 종목 */
  symbol: string;
  onSymbol: (symbol: string) => void;
  /** 공유한 차트를 내렸을 때 */
  onTakenDown: () => void;
}

/** 공유한 차트 하나: 그려 본 모습과 무엇을 그리는지. 가져오거나 내린다 */
export function SharedItem({ item, symbol, onSymbol, onTakenDown }: SharedItemProps) {
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const compile = useCompile(item.source, symbol);
  const [view, setView] = useState<'cards' | 'code'>('cards');
  const [line, setLine] = useState<number | null>(null);
  const [asking, setAsking] = useState(false);
  const follows = compile.result !== null && followsChart(compile.result.cards);
  const show = (at: number) => {
    setView('code');
    setLine(at);
  };

  const bring = () =>
    run(async () => {
      const { id } = await create(chartName(item.title), item.source);
      void navigate(`/strategies/${id}`);
    });

  return (
    <Panel
      title={item.title} sub={`${item.author} · ${mdhm(item.created)}`}
      actions={
        <>
          <Button onClick={() => setAsking(true)}>내리기</Button>
          <Button kind="primary" icon="download" busy={busy} onClick={bring}>내 전략으로 가져오기</Button>
        </>
      }
    >
      <div className={styles.body}>
        {error && <p role="alert" className={styles.error}><Icon name="warning" size={18} />{error}</p>}
        {item.description && <p className={styles.about}>{item.description}</p>}
        {item.removed > 0 && <p className={styles.about}>매매와 관련된 문장 {item.removed}개는 빼고 올린 차트예요.</p>}
        <SharedPreview source={item.source} symbol={symbol} onSymbol={follows ? onSymbol : undefined} onLine={show} />
        <section>
          <header className={styles.head}>
            <h3>무엇을 그리나요</h3>
            <Segmented
              label="보는 방법" size="s" value={view} onChange={setView}
              options={[{ value: 'cards', label: '문장' }, { value: 'code', label: '코드' }]}
            />
          </header>
          {view === 'cards' ? (
            <ConditionCards {...compile} source={item.source} />
          ) : (
            <div className={styles.code}>
              <Suspense fallback={<Skeleton height="100%" />}>
                <CodeEditor source={item.source} readOnly cursorLine={line} />
              </Suspense>
            </div>
          )}
        </section>
      </div>
      <TakeDown item={item} open={asking} onClose={() => setAsking(false)} onDone={onTakenDown} />
    </Panel>
  );
}

interface TakeDownProps {
  item: GalleryItem;
  open: boolean;
  onClose: () => void;
  onDone: () => void;
}

/** 공유한 차트를 내리기 전에 묻는다 */
function TakeDown({ item, open, onClose, onDone }: TakeDownProps) {
  const { busy, error, run } = useAction();
  const go = async () => {
    if (!(await run(() => api.del(`/gallery/${item.id}`)))) return;
    toast('공유한 차트를 내렸어요');
    onDone();
  };
  return (
    <Dialog
      open={open} onClose={onClose} size="s" title="공유한 차트를 내릴까요?"
      footer={
        <>
          <Button onClick={onClose}>그대로 두기</Button>
          <Button kind="danger" busy={busy} onClick={go}>내리기</Button>
        </>
      }
    >
      <p>‘{item.title}’ 차트가 공유 목록에서 사라져요. 내 전략으로 이미 가져온 차트는 그대로 있어요.</p>
      {error && <p role="alert" className={styles.error}><Icon name="warning" size={18} />{error}</p>}
    </Dialog>
  );
}
