// @vitest-environment jsdom
import { insertNewlineAndIndent } from "@codemirror/commands";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";
import { CodeEditor } from "./CodeEditor";

let editor: CodeEditor;
/** `|`가 있는 자리에 커서를 두고 연다. */
const open = (text: string) => {
  editor = new CodeEditor(text.replace("|", ""));
  editor.view.dispatch({ selection: { anchor: text.indexOf("|") } });
};
const typed = (text: string) => {
  const { view } = editor;
  for (const letter of text) {
    const { from, to } = view.state.selection.main;
    const insert = () => view.state.update({ changes: { from, to, insert: letter }, selection: { anchor: from + letter.length }, userEvent: "input.type" });
    if (!view.state.facet(EditorView.inputHandler).some((handler) => handler(view, from, to, letter, insert))) view.dispatch(insert());
  }
};
const enter = () => insertNewlineAndIndent(editor.view);
const now = () => {
  const { doc, selection } = editor.view.state;
  const text = doc.toString();
  return `${text.slice(0, selection.main.head)}|${text.slice(selection.main.head)}`;
};

describe("코드 적기", () => {
  afterEach(() => editor.destroy());

  it("중괄호를 연 줄 다음은 한 칸 들인다", () => {
    open("on candle(1m) {|");
    enter();
    expect(now()).toBe("on candle(1m) {\n    |");
    typed("signal = close > open");
    enter();
    expect(now()).toBe("on candle(1m) {\n    signal = close > open\n    |");
  });

  it("저절로 닫힌 중괄호 사이에서 줄을 바꾸면 가운데 줄을 들이고 닫는 것은 연 줄에 맞춘다", () => {
    open("on candle(1m) {\n    a = close\n    if a > open |\n}");
    typed("{");
    enter();
    expect(now()).toBe("on candle(1m) {\n    a = close\n    if a > open {\n        |\n    }\n}");
  });

  it("설명이 달린 줄과 빈 줄 다음도 자리가 맞는다", () => {
    open("on candle(1m) { // 1분마다 {|");
    enter();
    expect(now()).toBe("on candle(1m) { // 1분마다 {\n    |");
    editor.destroy();
    open("on candle(1m) {\n    a = close\n\n|");
    enter();
    expect(now()).toBe("on candle(1m) {\n    a = close\n\n\n    |");
  });

  it("줄의 가운데서 나누면 뒤의 글이 들여써진 채 내려간다", () => {
    open("on candle(1m) {\n    if signal {| buy(10주)\n    }\n}");
    enter();
    expect(now()).toBe("on candle(1m) {\n    if signal {\n        |buy(10주)\n    }\n}");
  });

  it("닫는 중괄호를 적으면 연 줄과 자리를 맞춘다", () => {
    open("on candle(1m) {\n    if signal {\n        buy(10주)\n        |");
    typed("}");
    expect(now()).toBe("on candle(1m) {\n    if signal {\n        buy(10주)\n    }|");
    enter();
    typed("}");
    expect(now()).toBe("on candle(1m) {\n    if signal {\n        buy(10주)\n    }\n}|");
  });

  it("바로 닫아도 자리가 맞고, 줄에 글이 있으면 적은 대로 둔다", () => {
    open("on candle(1m) {\n    if signal {\n        |");
    typed("}");
    expect(now()).toBe("on candle(1m) {\n    if signal {\n    }|");
    editor.destroy();
    open("on candle(1m) {\n    if signal { buy(10주) |");
    typed("}");
    expect(now()).toBe("on candle(1m) {\n    if signal { buy(10주) }|");
  });

  it("글을 통째로 바꿔도 커서가 남고, 한 번에 되돌린다", () => {
    const before = "on candle(1m) {\n    a = sma(close, 5)\n    b = a|\n}";
    open(before);
    editor.change("on candle(1m) {\n    a = sma(close, 20)\n    b = a\n}");
    expect(now()).toBe("on candle(1m) {\n    a = sma(close, 20)\n    b = a|\n}");
    expect(editor.state.get()).toMatchObject({ canUndo: true, canRedo: false });
    editor.undo();
    expect(editor.state.get().source).toBe(before.replace("|", ""));
    editor.redo();
    expect(editor.state.get().source).toContain("sma(close, 20)");
  });
});
