import { Suspense } from 'react';
import { Navigate, useParams } from 'react-router';
import { lazyFile } from '../shell/lazyFile';
import { useAlerts } from '../state/alerts';
import { useTitle } from '../state/title';
import { LinkTabs, Page, Panel, Skeleton } from '../ui';
import { AlertsTab } from './my/AlertsTab';
import { ConstitutionTab } from './my/ConstitutionTab';
import { HoldingsTab } from './my/HoldingsTab';
import { OrdersTab } from './my/OrdersTab';

// 차트를 그리는 코드는 이 탭을 열 때만 받는다
const GalleryTab = lazyFile(() => import('./my/GalleryTab'));

const TABS = {
  holdings: { label: '보유', Body: HoldingsTab },
  orders: { label: '주문', Body: OrdersTab },
  constitution: { label: '거래 헌법', Body: ConstitutionTab },
  alerts: { label: '알림', Body: AlertsTab },
  gallery: { label: '공유', Body: GalleryTab },
} as const;
type Tab = keyof typeof TABS;

const isTab = (name: string): name is Tab => name in TABS;
const pathOf = (tab: Tab) => (tab === 'holdings' ? '/my' : `/my/${tab}`);

/** 내 투자. 모의 계좌와 주문, 내가 정한 한도, 알림, 공유한 차트 */
export default function My() {
  const { tab = 'holdings' } = useParams();
  const unread = useAlerts().data?.filter((a) => !a.read).length ?? 0;
  const known = isTab(tab) ? TABS[tab] : null;
  useTitle(known && `내 투자 ${known.label}`);
  if (!known) return <Navigate to="/my" replace />;
  return (
    <Page title="내 투자">
      <LinkTabs
        label="내 투자"
        tabs={(Object.keys(TABS) as Tab[]).map((name) => ({
          to: pathOf(name), end: name === 'holdings',
          label: name === 'alerts' && unread > 0 ? `${TABS[name].label} ${unread}` : TABS[name].label,
        }))}
      />
      <Suspense fallback={<Panel><Skeleton height={320} /></Panel>}>
        <known.Body />
      </Suspense>
    </Page>
  );
}
