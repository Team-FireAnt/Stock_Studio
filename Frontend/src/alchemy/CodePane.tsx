import { useEffect, useMemo, useRef } from "react";
import { classes } from "@/components/ui";
import { useStock } from "@/lib/stocks";
import type { CodeEditor } from "./CodeEditor";
import { leaderOf, STOCK_CODE, tokenizeLine } from "./words";
import "./alchemy.css";

/** 편집기를 화면에 붙인다. 떼어 내도 편집기는 살아 있다. */
export function CodePane({ editor, className }: { editor: CodeEditor; className?: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = box.current!;
    element.append(editor.view.dom);
    editor.view.requestMeasure();
    return () => {
      if (editor.view.dom.parentElement === element) editor.view.dom.remove();
    };
  }, [editor]);
  return <div ref={box} className={classes("code-pane", className)} />;
}

interface LeaderLine { number: number; text: string; code: string; name: string }

/** 기준 종목을 적은 줄과 그 종목의 지금 이름. 없거나 이름을 모르면 null이다. */
export function useLeaderLine(source: string): LeaderLine | null {
  const leader = useMemo(() => leaderOf(source), [source]);
  const code = leader && STOCK_CODE.test(leader.text) ? leader.text : null;
  const name = useStock(code)?.name;
  return useMemo(() => {
    if (!leader || !code || !name) return null;
    const number = source.slice(0, leader.from).split("\n").length;
    return { number, text: source.split("\n")[number - 1], code, name };
  }, [source, leader, code, name]);
}

/** 색칠한 코드 한 줄. 기준 종목을 적은 줄이면 종목 코드의 자리에 이름을 보여 준다(FE-STRAT-20). */
export function CodeLine({ text, leader }: { text: string; leader: LeaderLine | null }) {
  return (
    <>
      {tokenizeLine(text).map((token) => (
        leader && token.kind === "string"
          ? <span key={token.from} className="code-string">"<span className="code-leader" title={`종목 코드 ${leader.code}`}>{leader.name}</span>"</span>
          : <span key={token.from} className={token.kind === "space" || token.kind === "sign" ? undefined : `code-${token.kind}`}>{token.text}</span>
      ))}
    </>
  );
}

/** 읽기만 하는 코드. */
export function CodeView({ source, marked, onLine, className, label = "전략 코드" }: {
  source: string;
  /** 색을 칠할 줄(1부터). */
  marked?: ReadonlySet<number>;
  onLine?: (line: number) => void;
  className?: string;
  label?: string;
}) {
  const leader = useLeaderLine(source);
  const lines = useMemo(() => source.replace(/\n+$/, "").split("\n"), [source]);
  const list = useRef<HTMLOListElement>(null);
  const first = marked?.size ? Math.min(...marked) : null;
  useEffect(() => {
    if (first) list.current?.children[first - 1]?.scrollIntoView({ block: "nearest" });
  }, [first]);
  return (
    <ol ref={list} className={classes("code-view", className)} aria-label={label} tabIndex={0}>
      {lines.map((line, index) => {
        const number = index + 1;
        return (
          <li key={number} className={classes(marked?.has(number) && "marked")} onClick={onLine && (() => onLine(number))}>
            {line === "" ? "\n" : <CodeLine text={line} leader={number === leader?.number ? leader : null} />}
          </li>
        );
      })}
    </ol>
  );
}
