import {
  autocompletion, closeBrackets, closeBracketsKeymap, completionKeymap, snippet, startCompletion,
  type Completion, type CompletionContext, type CompletionResult,
} from "@codemirror/autocomplete";
import { defaultKeymap, history, historyKeymap, indentWithTab, redo, redoDepth, undo, undoDepth } from "@codemirror/commands";
import { bracketMatching, getIndentation, indentService, indentUnit } from "@codemirror/language";
import { lintKeymap, setDiagnostics, type Diagnostic } from "@codemirror/lint";
import { highlightSelectionMatches, search, searchKeymap } from "@codemirror/search";
import { EditorState, RangeSetBuilder, StateEffect, StateField, Transaction, type Extension, type Text } from "@codemirror/state";
import {
  Decoration, drawSelection, EditorView, highlightActiveLine, highlightActiveLineGutter, hoverTooltip, keymap, lineNumbers, ViewPlugin, WidgetType,
  type DecorationSet, type Tooltip, type ViewUpdate,
} from "@codemirror/view";
import { marketLabel, stockOf } from "@/lib/stocks";
import { createStore, type Store } from "@/lib/store";
import type { CodeError, Stock } from "@/lib/types";
import { definitions } from "./conditions";
import { matchLeader, leaderExists, searchLeader } from "./leader";
import { COLORS, leaderOf, offsetOf, readToken, SHAPES, STOCK_CODE, wordAt, WORD_BY_NAME, WORDS } from "./words";
import "./alchemy.css";

// 코드 편집기(FE-STRAT-05). 화면에 붙어 있지 않아도 살아 있어서, 카드와 대화가 고친 것도 같은 되돌리기에 쌓인다.

export interface CodeEditorState { source: string; canUndo: boolean; canRedo: boolean }

const UNDO_STEPS = 200; // FE-STRAT-04
const redraw = StateEffect.define<null>();

// ---------------------------------------------------------------- 색

const marks = new Map<string, Decoration>();
const markOf = (kind: string): Decoration => {
  let mark = marks.get(kind);
  if (!mark) marks.set(kind, (mark = Decoration.mark({ class: `code-${kind}` })));
  return mark;
};

function paint(view: EditorView): DecorationSet {
  const builder = new RangeSetBuilder<Decoration>();
  for (const { from, to } of view.visibleRanges) {
    for (let at = from; at <= to;) {
      const line = view.state.doc.lineAt(at);
      for (let column = 0; column < line.length;) {
        const { kind, end } = readToken(line.text, column);
        if (kind !== "space" && kind !== "sign") builder.add(line.from + column, line.from + end, markOf(kind));
        column = end;
      }
      at = line.to + 1;
    }
  }
  return builder.finish();
}

const colors = ViewPlugin.fromClass(class {
  decorations: DecorationSet;
  constructor(view: EditorView) {
    this.decorations = paint(view);
  }
  update(update: ViewUpdate) {
    if (update.docChanged || update.viewportChanged) this.decorations = paint(update.view);
  }
}, { decorations: (plugin) => plugin.decorations });

// ---------------------------------------------------------------- 기준 종목의 이름

class LeaderName extends WidgetType {
  readonly code: string;
  readonly name: string;
  readonly pick: () => void;
  constructor(code: string, name: string, pick: () => void) {
    super();
    this.code = code;
    this.name = name;
    this.pick = pick;
  }
  override eq(other: LeaderName): boolean {
    return other.code === this.code && other.name === this.name;
  }
  toDOM(): HTMLElement {
    const element = document.createElement("span");
    element.className = "code-leader";
    element.textContent = this.name;
    element.title = `종목 코드 ${this.code}. 눌러서 바꿔요`;
    element.addEventListener("mousedown", (event) => {
      event.preventDefault();
      this.pick();
    });
    return element;
  }
  override ignoreEvent(): boolean {
    return true;
  }
}

/** 코드 자리를 이름으로 보여 준다. 저장되는 글은 종목 코드 그대로다. */
function leaderNames(pick: () => void): Extension {
  const build = (state: EditorState): DecorationSet => {
    const leader = leaderOf(state.doc.toString());
    const stock = leader && STOCK_CODE.test(leader.text) ? stockOf(leader.text) : null;
    if (!leader || !stock) return Decoration.none;
    return Decoration.set(Decoration.replace({ widget: new LeaderName(leader.text, stock.name, pick) }).range(leader.from, leader.to));
  };
  const field = StateField.define<DecorationSet>({
    create: build,
    update: (value, transaction) => (transaction.docChanged || transaction.effects.some((effect) => effect.is(redraw)) ? build(transaction.state) : value),
    provide: (self) => [
      EditorView.decorations.from(self),
      EditorView.atomicRanges.of((view) => view.state.field(self, false) ?? Decoration.none),
    ],
  });
  return field;
}

// ---------------------------------------------------------------- 자동완성

const KIND_TYPE = { keyword: "keyword", field: "property", function: "function", output: "method" } as const;
const WORD_OPTIONS: Completion[] = WORDS.map((word) => ({
  label: word.name, type: KIND_TYPE[word.kind], detail: word.form, info: word.help,
  apply: word.snippet ? snippet(word.snippet) : undefined,
  boost: word.name.includes(".") ? -1 : 0,
}));

/** 따옴표 안에 있으면 어느 문장의 몇 번째 글자 칸인지. 아니면 null. */
export function stringSlot(before: string): { call: string; index: number; from: number } | null {
  let open = -1;
  for (let at = 0; at < before.length; at += 1) {
    if (before[at] === "\\" && open >= 0) at += 1;
    else if (before[at] === '"') open = open < 0 ? at : -1;
    else if (open < 0 && before.startsWith("//", at)) return null;
  }
  if (open < 0) return null;
  const head = before.slice(0, open);
  const call = /\b(plot|hline|marker|panel)\s*\((?!.*\b(?:plot|hline|marker|panel)\s*\()/.exec(head);
  const strings = call ? (head.slice(call.index).match(/"(?:[^"\\]|\\.)*"/g)?.length ?? 0) : 0;
  return { call: call?.[1] ?? "", index: strings, from: open + 1 };
}

async function complete(context: CompletionContext): Promise<CompletionResult | null> {
  const line = context.state.doc.lineAt(context.pos);
  const before = line.text.slice(0, context.pos - line.from);
  const leader = /^[ \t]*leader[ \t]*=[ \t]*"([^"]*)$/.exec(before);
  if (leader) {
    const text = leader[1].trim();
    if (!text) return null;
    const stocks = await searchLeader(text, 8).catch(() => [] as Stock[]);
    if (context.aborted || stocks.length === 0) return null;
    const from = line.from + before.length - leader[1].length;
    return {
      from, filter: false,
      options: stocks.map((stock) => ({
        label: stock.name, detail: `${stock.code} ${marketLabel(stock.market)}`, type: "class",
        apply: (view: EditorView) => {
          const place = leaderOf(view.state.doc.toString());
          if (place) view.dispatch({ changes: { from: place.from, to: place.to, insert: stock.code }, userEvent: "input.complete" });
        },
      })),
    };
  }
  const slot = stringSlot(before);
  if (slot) {
    const at = slot.call === "marker" ? slot.index : slot.call === "plot" || slot.call === "hline" ? slot.index + 1 : 0;
    const names = at === 1 ? COLORS : at === 2 ? SHAPES : null;
    return names && { from: line.from + slot.from, options: names.map((name) => ({ label: name, type: "constant" })) };
  }
  if (before.includes("//")) return null;
  const word = /[\p{L}_][\p{L}\p{N}_.]*$/u.exec(before);
  if (!word && !context.explicit) return null;
  const known = definitions(context.state.doc.sliceString(0, line.from));
  return {
    from: word ? line.from + word.index : context.pos,
    options: [...[...known].map(([name, value]) => ({ label: name, type: "variable", detail: "정한 이름", info: value, boost: 2 })), ...WORD_OPTIONS],
    validFor: /^[\p{L}\p{N}_.]*$/u,
  };
}

// ---------------------------------------------------------------- 낱말 설명

function wordHelp(view: EditorView, position: number): Tooltip | null {
  const line = view.state.doc.lineAt(position);
  const token = wordAt(line.text, position - line.from);
  if (!token) return null;
  const word = WORD_BY_NAME.get(token.text);
  const value = word ? null : definitions(view.state.doc.toString()).get(token.text);
  if (!word && !value) return null;
  return {
    pos: line.from + token.from, end: line.from + token.to, above: true,
    create: () => {
      const box = document.createElement("div");
      box.className = "code-help";
      const form = box.appendChild(document.createElement("code"));
      form.textContent = word ? `${word.kind === "field" ? `${word.name} · ` : ""}${word.form}` : `${token.text} = ${value}`;
      const text = box.appendChild(document.createElement("p"));
      text.textContent = word?.help ?? "위에서 정한 이름이에요. 봉마다 다시 계산해요.";
      return { dom: box };
    },
  };
}

const PHRASES = EditorState.phrases.of({
  Find: "찾기", Replace: "바꿀 말", next: "다음", previous: "앞", all: "모두", "match case": "대소문자 가리기", "by word": "낱말만", regexp: "정규식",
  replace: "바꾸기", "replace all": "모두 바꾸기", close: "닫기", "current match": "지금 찾은 곳", "on line": "줄", "replaced $ matches": "$곳을 바꿨어요",
  "replaced match on line $": "$줄을 바꿨어요", Completions: "자동완성", "Go to line": "줄로 가기", go: "가기", Diagnostics: "틀린 곳", "No diagnostics": "틀린 곳이 없어요",
});

/** `{`로 끝난 줄 다음은 한 칸 들이고, `}`로 시작하는 줄은 한 칸 낸다. */
const indentation = indentService.of((context, position) => {
  const { doc } = context.state;
  const line = doc.lineAt(position);
  // Enter를 누른 참이면 커서 앞의 글이 윗줄이 된다.
  let above = context.simulatedBreak === position ? line.text.slice(0, position - line.from) : "";
  for (let number = line.number - 1; number > 0 && !above.trim(); number -= 1) above = doc.line(number).text;
  if (!above.trim()) return 0;
  const base = /^[ \t]*/.exec(above)![0].replace(/\t/g, "    ").length;
  const opens = /[{([]$/.test(above.replace(/\/\/.*$/, "").trimEnd()) ? 4 : 0;
  const closes = /^[ \t]*[})\]]/.test(context.textAfterPos(position)) ? 4 : 0;
  return Math.max(0, base + opens - closes);
});

const sourceOf = (doc: Text): string => doc.toString();

export class CodeEditor {
  readonly view: EditorView;
  readonly state: Store<CodeEditorState>;
  /** 기준 종목의 이름을 눌렀을 때 한다. */
  onPickLeader: () => void = () => {};
  private errors: CodeError[] = [];
  private leaderProblem: Diagnostic | null = null;
  private asked = "";

  constructor(source: string) {
    this.state = createStore<CodeEditorState>({ source, canUndo: false, canRedo: false });
    this.view = new EditorView({
      state: EditorState.create({
        doc: source,
        extensions: [
          lineNumbers(), highlightActiveLineGutter(), highlightActiveLine(), drawSelection(), history({ minDepth: UNDO_STEPS }),
          indentUnit.of("    "), indentation, EditorState.tabSize.of(4), closeBrackets(), bracketMatching(), colors,
          EditorState.languageData.of(() => [{ commentTokens: { line: "//" }, closeBrackets: { brackets: ["(", "[", "{", '"'] } }]),
          leaderNames(() => this.onPickLeader()),
          autocompletion({ override: [complete], icons: false }), hoverTooltip(wordHelp, { hoverTime: 250 }),
          search({ top: true }), highlightSelectionMatches(), PHRASES,
          keymap.of([...closeBracketsKeymap, ...completionKeymap, ...searchKeymap, ...historyKeymap, ...lintKeymap, indentWithTab, ...defaultKeymap]),
          EditorView.contentAttributes.of({ "aria-label": "전략 코드", spellcheck: "false", autocorrect: "off", autocapitalize: "off" }),
          EditorView.updateListener.of((update) => this.updated(update)),
          // 한 줄을 고친 뒤 닫는 중괄호를 적으면 그 줄의 자리를 맞춘다.
          EditorView.inputHandler.of((view, from, to, text) => this.closeBlock(view, from, to, text)),
        ],
      }),
    });
    queueMicrotask(() => void this.settleLeader());
  }

  destroy(): void {
    this.view.destroy();
  }

  private updated(update: ViewUpdate): void {
    const { state } = update;
    const next = { source: update.docChanged ? sourceOf(state.doc) : this.state.get().source, canUndo: undoDepth(state) > 0, canRedo: redoDepth(state) > 0 };
    const now = this.state.get();
    if (next.source !== now.source || next.canUndo !== now.canUndo || next.canRedo !== now.canRedo) this.state.set(next);
    if (update.docChanged || update.selectionSet || update.focusChanged) queueMicrotask(() => void this.settleLeader());
  }

  private closeBlock(view: EditorView, from: number, to: number, text: string): boolean {
    if (text !== "}" || from !== to) return false;
    const line = view.state.doc.lineAt(from);
    if (view.state.sliceDoc(line.from, from).trim() || view.state.sliceDoc(from, line.to).trim()) return false;
    const width = Math.max(0, (getIndentation(view.state, line.from) ?? 4) - 4);
    view.dispatch({ changes: { from: line.from, to: line.to, insert: `${" ".repeat(width)}}` }, selection: { anchor: line.from + width + 1 }, userEvent: "input.type" });
    return true;
  }

  /** 글을 통째로 바꾼다. 바뀐 곳만 고쳐서 커서와 되돌리기가 그대로 남는다. */
  change(source: string): void {
    const now = sourceOf(this.view.state.doc);
    if (source === now) return;
    let start = 0;
    const limit = Math.min(now.length, source.length);
    while (start < limit && now[start] === source[start]) start += 1;
    let end = 0;
    while (end < limit - start && now[now.length - 1 - end] === source[source.length - 1 - end]) end += 1;
    this.view.dispatch({ changes: { from: start, to: now.length - end, insert: source.slice(start, source.length - end) }, annotations: Transaction.userEvent.of("replace") });
  }

  edit(from: number, to: number, text: string): void {
    this.view.dispatch({ changes: { from, to, insert: text }, annotations: Transaction.userEvent.of("replace") });
  }

  undo = (): void => void undo(this.view);
  redo = (): void => void redo(this.view);

  /** 줄과 칸(1부터)으로 가서 보여 준다. */
  goTo(line: number, column: number): void {
    const at = offsetOf(this.state.get().source, line, column);
    this.view.dispatch({ selection: { anchor: at }, effects: EditorView.scrollIntoView(at, { y: "center" }) });
    this.view.focus();
  }

  setErrors(errors: CodeError[]): void {
    this.errors = errors;
    this.showErrors();
  }

  private showErrors(): void {
    const source = this.state.get().source;
    const leader = leaderOf(source);
    const list = this.errors.flatMap<Diagnostic>((error) => {
      const from = offsetOf(source, error.line, error.column);
      const to = Math.max(from + 1, offsetOf(source, error.end_line, error.end_column));
      // 이름을 아직 코드로 바꾸지 않은 자리는 아래의 안내가 대신한다.
      if (leader && from <= leader.from && to >= leader.to && (this.leaderProblem || this.typingLeader())) return [];
      return [{ from: Math.min(from, source.length), to: Math.min(to, source.length), severity: "error", message: error.message }];
    });
    if (this.leaderProblem) list.push({ ...this.leaderProblem, from: Math.min(this.leaderProblem.from, source.length), to: Math.min(this.leaderProblem.to, source.length) });
    this.view.dispatch(setDiagnostics(this.view.state, list.sort((a, b) => a.from - b.from)));
  }

  /** 지금 기준 종목의 따옴표 안에서 이름을 적고 있는지. */
  typingLeader(): boolean {
    const leader = leaderOf(this.state.get().source);
    if (!leader || STOCK_CODE.test(leader.text) || !this.view.hasFocus) return false;
    const { head } = this.view.state.selection.main;
    return head >= leader.from && head <= leader.to;
  }

  /** 적은 이름을 종목 코드로 바꾸고, 코드면 이름을 읽어 보여 준다. 적는 동안에는 건드리지 않는다. */
  private async settleLeader(): Promise<void> {
    const leader = leaderOf(this.state.get().source);
    const text = leader?.text.trim() ?? "";
    if (!leader || !text || this.typingLeader()) {
      if (this.leaderProblem || (this.asked && !this.typingLeader())) this.setLeaderProblem(null);
      this.asked = "";
      return;
    }
    if (text === this.asked) return;
    this.asked = text;
    this.setLeaderProblem(null);
    if (STOCK_CODE.test(text)) {
      if (stockOf(text)) return this.view.dispatch({ effects: redraw.of(null) });
      const exists = await leaderExists(text);
      if (this.asked !== text) return;
      this.view.dispatch({ effects: redraw.of(null) });
      if (exists === false) this.setLeaderProblem(`${text} 종목이 없어요. 회사 이름으로 적어 보세요.`);
      return;
    }
    const match = await searchLeader(text).then((found) => matchLeader(text, found)).catch(() => null);
    if (this.asked !== text) return;
    if (match === null) this.setLeaderProblem("종목을 찾지 못했어요. 서버에 닿지 못했어요.");
    else if (match.kind === "one") this.setLeader(match.stock.code);
    else if (match.kind === "none") this.setLeaderProblem(`"${text}"에 맞는 종목이 없어요.`);
    else this.setLeaderProblem(`"${text}"에 맞는 종목이 여럿이에요. 골라 주세요.`, match.stocks);
  }

  setLeader(code: string): void {
    const leader = leaderOf(this.state.get().source);
    if (!leader) return;
    this.leaderProblem = null;
    this.edit(leader.from, leader.to, code);
  }

  private setLeaderProblem(message: string | null, choices: Stock[] = []): void {
    const leader = leaderOf(this.state.get().source);
    if (message === null && this.leaderProblem === null) return;
    this.leaderProblem = message === null || !leader ? null : {
      from: leader.from - 1, to: leader.to + 1, severity: "error", message,
      actions: choices.map((stock) => ({ name: `${stock.name} ${stock.code}`, apply: () => this.setLeader(stock.code) })),
    };
    this.showErrors();
  }

  /** 지금 자리에서 자동완성을 연다. */
  suggest(): void {
    this.view.focus();
    startCompletion(this.view);
  }
}
