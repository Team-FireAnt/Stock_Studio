import { lazy, Suspense, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import { Skeleton } from "./components/ui";
import { useLoginPath, useUser, type SentToLogin } from "./lib/user";
import { PageBoundary, Shell } from "./shell/Shell";

// 화면의 파일은 그 화면을 열 때 받는다(FE-UI-05).
const Home = lazy(() => import("./pages/home/HomePage"));
const Stock = lazy(() => import("./pages/stock/StockPage"));
const Index = lazy(() => import("./pages/index/IndexPage"));
const Strategies = lazy(() => import("./pages/strategies/StrategiesPage"));
const Backtests = lazy(() => import("./pages/backtests/BacktestsPage"));
const Debugger = lazy(() => import("./pages/debugger/DebuggerPage"));
const Charts = lazy(() => import("./pages/charts/ChartsPage"));
const My = lazy(() => import("./pages/my/MyPage"));
const Data = lazy(() => import("./pages/data/DataPage"));
const Auth = lazy(() => import("./pages/auth/AuthPage"));

/** 로그인이 필요한 화면(FE-ACCT-12). 로그인하면 가려던 곳으로 돌아온다. */
function Private({ children }: { children: ReactNode }) {
  const user = useUser();
  const login = useLoginPath();
  if (user === undefined) return <Waiting />;
  if (user === null) return <Navigate replace to={login} state={{ sentFor: "page" } satisfies SentToLogin} />;
  return <>{children}</>;
}

const Waiting = () => <div className="page"><Skeleton rows={6} height={44} /></div>;

export function App() {
  return (
    <BrowserRouter>
      <Shell>
        <PageBoundary>
          <Suspense fallback={<Waiting />}>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/stock/:symbol/:tab?" element={<Stock />} />
              <Route path="/index/:name" element={<Index />} />
              <Route path="/strategies/:id?/:view?/:run?" element={<Private><Strategies /></Private>} />
              <Route path="/backtests/:id?" element={<Private><Backtests /></Private>} />
              <Route path="/backtests/:id/debug/:no" element={<Private><Debugger /></Private>} />
              <Route path="/charts" element={<Private><Charts /></Private>} />
              <Route path="/my/:tab?" element={<Private><My /></Private>} />
              <Route path="/data" element={<Private><Data /></Private>} />
              <Route path="/login" element={<Auth mode="login" />} />
              <Route path="/signup" element={<Auth mode="signup" />} />
              <Route path="*" element={<div className="empty page-problem"><strong>없는 화면이에요</strong><span>주소를 다시 확인해 주세요.</span></div>} />
            </Routes>
          </Suspense>
        </PageBoundary>
      </Shell>
    </BrowserRouter>
  );
}
