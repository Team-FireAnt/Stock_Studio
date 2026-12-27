import { Suspense, type ComponentType } from 'react';
import { createBrowserRouter, type RouteObject } from 'react-router';
import { RouterProvider } from 'react-router/dom';
import { NotFound, PageBones, PageError } from './shell/Fallback';
import { lazyFile } from './shell/lazyFile';
import { Shell } from './shell/Shell';
import { usePageTitle } from './state/title';

/** 처음 열 때 그 화면의 파일만 받는다. 오류는 그 화면 안에서만 난다 */
function page(path: string, title: string, load: () => Promise<{ default: ComponentType }>): RouteObject {
  const Body = lazyFile(load);
  return {
    path,
    errorElement: <PageError />,
    element: (
      <>
        <PageTitle text={title} />
        <Suspense fallback={<PageBones />}>
          <Body />
        </Suspense>
      </>
    ),
  };
}

/** 화면보다 먼저 놓아서, 화면이 useTitle 로 "삼성전자" 같은 더 자세한 제목을 정하면 그것이 남는다 */
function PageTitle({ text }: { text: string }) {
  usePageTitle(text);
  return null;
}

const router = createBrowserRouter([
  {
    element: <Shell />,
    errorElement: <PageError />,
    children: [
      page('/', '홈', () => import('./pages/Home')),
      page('/stock/:symbol/:tab?', '종목', () => import('./pages/Stock')),
      page('/strategies/:id?/:view?/:run?', '전략', () => import('./pages/Strategies')),
      page('/backtests/:id?', '백테스트', () => import('./pages/Backtests')),
      page('/backtests/replay/:run?', '하루 재생', () => import('./pages/backtests/replay/Replays')),
      page('/backtests/:id/debug/:no', '전략 디버거', () => import('./pages/Debug')),
      page('/runs/:id?', '실행', () => import('./pages/Runs')),
      page('/charts', '멀티차트', () => import('./pages/Charts')),
      page('/my/:tab?', '내 투자', () => import('./pages/My')),
      page('/data', '데이터 상태', () => import('./pages/Data')),
      { path: '*', element: <NotFound /> },
    ],
  },
]);

export const App = () => <RouterProvider router={router} />;
