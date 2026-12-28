import { useSearchParams } from 'react-router';
import { useApi } from '../../api/client';
import type { GalleryItem } from '../../api/types';
import { mdhm } from '../../format';
import { useFocusMain } from '../../parts/useFocusMain';
import { useDrawable } from '../../state/stock';
import { ButtonLink, Empty, Loaded, Panel, Skeleton } from '../../ui';
import styles from './GalleryTab.module.css';
import { SharedItem } from './SharedItem';

/** 종목을 정하지 않은 코드를 처음에 그려 볼 종목(SK하이닉스) */
const FIRST = '000660';

/** 매매 규칙과, 가진 종목이나 산 가격을 보는 그림을 뺀 차트 코드를 구경하고 내 전략으로 가져온다 */
export default function GalleryTab() {
  const [params, setParams] = useSearchParams();
  const asked = Number(params.get('item'));
  const symbol = useDrawable(params.get('symbol') ?? FIRST);
  const shared = useApi<GalleryItem[]>('/gallery');
  const focusMain = useFocusMain();
  const go = (next: { item?: number; symbol?: string }) =>
    setParams((now) => {
      for (const [key, value] of Object.entries(next)) now.set(key, String(value));
      return now;
    }, { replace: true, preventScrollReset: true });

  return (
    <Loaded from={shared} skeleton={<Bones />}>
      {(items) => {
        const item = items.find((i) => i.id === asked) ?? items[0];
        if (!item) return <Nothing />;
        return (
          <div className={styles.columns}>
            <Panel title="공유한 차트" flush>
              <ul className={styles.list}>
                {items.map((i) => (
                  <li key={i.id}>
                    <button type="button" aria-current={i === item || undefined} onClick={() => go({ item: i.id })}>
                      <strong>{i.title}</strong>
                      <span className={styles.about}>{i.description || '설명이 없어요'}</span>
                      <span>{i.author} · {mdhm(i.created)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </Panel>
            <SharedItem
              key={item.id} item={item} symbol={symbol} onSymbol={(next) => go({ symbol: next })}
              onTakenDown={() => {
                shared.set((all) => all?.filter((i) => i !== item));
                focusMain();
              }}
            />
          </div>
        );
      }}
    </Loaded>
  );
}

const Nothing = () => (
  <Panel>
    <Empty
      icon="share" title="아직 공유한 차트가 없어요" className={styles.empty}
      text="전략 화면의 내 전략에서 전략 옆 점 세 개를 누르고 ‘차트 공유하기’를 고르세요. 매매 규칙과, 가진 종목이나 산 가격을 보는 그림은 빼고 올라와요."
      action={<ButtonLink to="/strategies">전략 화면으로 가기</ButtonLink>}
    />
  </Panel>
);

const Bones = () => (
  <div className={styles.columns}>
    <Panel title="공유한 차트"><Skeleton height={220} /></Panel>
    <Panel><Skeleton height={520} /></Panel>
  </div>
);
