import { agoLabel, timeLabel } from "@/lib/clock";
import type { LiveStrategy } from "@/lib/types";

/** 켜 둔 매매 전략이 판단하지 못하고 있는 까닭(FE-RUN-09). 시세가 아니라 전략을 돌리는 프로그램이 멈췄으면 서버가 문장으로 알려 준다. */
export function SilentNotice({ live }: { live: LiveStrategy }) {
  if (live.no_data_since === null) return null;
  return (
    <p className="notice warn">
      {live.errors[0] ?? `${agoLabel(live.no_data_since)}(${timeLabel(live.no_data_since)})부터 새 봉이 오지 않아요. 시세가 다시 오면 이어서 판단해요.`}
    </p>
  );
}
