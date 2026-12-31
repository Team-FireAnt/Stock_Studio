import { useMemo } from "react";
import { CodeLine, useLeaderLine } from "./CodePane";
import { diffLines, trimDiff } from "./diff";
import "./alchemy.css";

/** 두 코드에서 다른 줄. `whole`이면 같은 줄도 모두 보여 준다. */
export function DiffView({ before, after, whole, label }: { before: string; after: string; whole?: boolean; label: string }) {
  const lines = useMemo(() => {
    const all = diffLines(before, after);
    return whole ? all : trimDiff(all);
  }, [before, after, whole]);
  const leaders = [useLeaderLine(before), useLeaderLine(after)];
  return (
    <ol className="diff-view" aria-label={label} tabIndex={0}>
      {lines.map((line, index) => (
        line === null ? <li key={index} className="skip">⋯</li> : (
          <li key={index} className={line.kind}>
            <span className="diff-sign" aria-label={line.kind === "add" ? "더한 줄" : line.kind === "remove" ? "뺀 줄" : undefined}>{line.kind === "add" ? "+" : line.kind === "remove" ? "−" : ""}</span>
            <CodeLine text={line.text} leader={leaders.find((leader) => leader?.text === line.text) ?? null} />
          </li>
        )
      ))}
    </ol>
  );
}
