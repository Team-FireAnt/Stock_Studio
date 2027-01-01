import type { ComponentType } from "react";
import { useParams } from "react-router";
import { NavLink } from "@/components/link";
import { Empty } from "@/components/ui";
import { AccountBadge } from "@/strategy/account";
import { LivePanel } from "@/strategy/LivePanel";
import { AlertList } from "./AlertList";
import { ConstitutionTab } from "./Constitution";
import { ConnectionTab } from "./ConnectionTab";
import { Holdings } from "./Holdings";
import { Orders } from "./Orders";
import { StrategyList } from "./StrategyList";
import "@/strategy/strategy.css";
import "./my.css";

const TABS: { id: string; label: string; Tab: ComponentType }[] = [
  { id: "", label: "보유", Tab: Holdings }, { id: "orders", label: "주문", Tab: Orders }, { id: "live", label: "매매 전략 기록", Tab: Live },
  { id: "constitution", label: "거래 헌법", Tab: ConstitutionTab }, { id: "alerts", label: "알림", Tab: AlertList }, { id: "strategies", label: "전략", Tab: StrategyList },
  { id: "connection", label: "계좌 연결", Tab: ConnectionTab },
];

export default function MyPage() {
  const { tab = "" } = useParams();
  const shown = TABS.find((item) => item.id === tab);
  return (
    <div className="page my-page">
      <header className="page-head row"><h1>내 투자</h1><AccountBadge long /></header>
      <nav className="tabs my-tabs" aria-label="내 투자">
        {TABS.map((item) => <NavLink key={item.id} to={item.id ? `/my/${item.id}` : "/my"} end className={({ isActive }) => (isActive ? "tab active" : "tab")}>{item.label}</NavLink>)}
      </nav>
      {shown ? <shown.Tab /> : <section className="card"><Empty title="없는 화면이에요">주소를 다시 확인해 주세요.</Empty></section>}
    </div>
  );
}

function Live() {
  return <LivePanel empty={<Empty title="켜 둔 매매 전략이 없어요" icon="play">전략 화면이나 윗줄의 전략 등에서 켜면 서버가 창을 닫아도 돌려요. 지난 기록은 아래에 남아요.</Empty>} />;
}
