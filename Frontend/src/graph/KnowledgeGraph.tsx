import { useEffect, useState } from "react";
import { Calendar } from "@/components/Calendar";
import { Icon } from "@/components/Icon";
import { PopoverButton } from "@/components/ui";
import { addDays, dayLabel, dayOf, dayStart, isoOf, marketState, momentLabel, secondsOf, serverNow, timeLabel } from "@/lib/clock";
import { useStore } from "@/lib/store";
import { useGraph, useMore, usePath, useRelations, useWatchedGraph } from "./data";
import { GraphView } from "./GraphView";
import { codeOf, companyId } from "./model";

/** 종목 화면의 지식 그래프. 날짜를 고르면 그날까지 알려진 것만 보인다(관계 명세 10.1). 종목이 바뀌면 `key`로 새로 만든다. */
export function KnowledgeGraph({ code, onCenter }: { code: string; onCenter?: (id: string) => void }) {
  const path = usePath(companyId(code));
  const { center } = path;
  const [day, setDay] = useState<string | null>(null);
  const at = day === null ? undefined : isoOf(dayStart(addDays(day, 1)) - 1);
  const [more, showMore] = useMore(center);
  const query = useGraph(center, at, more);
  const relations = useRelations(codeOf(center), at === undefined ? undefined : secondsOf(at));
  useWatchedGraph(day === null ? center : null);
  useEffect(() => onCenter?.(center), [onCenter, center]);

  const today = useStore(marketState)?.day ?? dayOf(serverNow());
  // 다시 읽지 못하면 앞서 읽은 관계가 남는다. 지금이 아니라 읽은 때를 적는다.
  const readAt = query.data ? secondsOf(query.data.at) : serverNow();
  const caption = day ? `${dayLabel(day)}까지 알려진 것` : `${dayOf(readAt) === today ? timeLabel(readAt) : momentLabel(readAt)}까지 알려진 것`;
  const reload = () => void Promise.all([query.reload(), relations.reload()]);
  return (
    <GraphView
      path={path} graph={query.data} error={query.error} onRetry={reload} relations={relations.data} past={day !== null} caption={caption} onMore={showMore}
      controls={
        <>
          {day === null ? <button type="button" className="icon-button" aria-label="다시 읽기" title="다시 읽기" onClick={reload}><Icon name="refresh" size={18} /></button>
            : <button type="button" className="button small" onClick={() => setDay(null)}>지금으로</button>}
          <PopoverButton label="날짜 고르기" title="그날까지 알려진 것만 보기" button={<>{day ? dayLabel(day) : "날짜"} <Icon name="down" size={14} /></>}>
            {(close) => <Calendar value={day ?? today} last={today} enabled={(next) => next <= today} onChange={(next) => { setDay(next === today ? null : next); close(); }} />}
          </PopoverButton>
        </>
      }
    />
  );
}
