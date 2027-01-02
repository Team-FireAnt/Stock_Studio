// 조건 카드와 조건의 값을 짝짓는다.
//
// 컴파일러의 카드는 변수를 풀어 쓴 글이고, VM의 조건 값은 코드에 적힌 그대로의 글이다. 두 글이 달라서 차례나 글만 보고는
// 짝을 틀릴 수 있다. 코드의 `이름 = 식` 줄로 변수를 풀고 괄호와 빈칸을 뺀 글로 견준다.

import { tokenizeLine } from "./words";

/** 변수를 거듭 이어 쓴 코드는 푼 글이 끝없이 길어질 수 있다. 이보다 길면 풀지 않는다. */
const LONGEST = 4_000;

/** 문서에서 정한 이름과 그 식. 괄호 안에서 줄을 바꾼 식은 한 줄로 잇는다. */
export function definitions(source: string): Map<string, string> {
  const found = new Map<string, string>();
  const lines = source.split("\n");
  for (let index = 0; index < lines.length; index += 1) {
    const start = /^[ \t]*([\p{L}_][\p{L}\p{N}_]*)[ \t]*=(?!=)/u.exec(lines[index]);
    if (!start || start[1] === "leader" || start[1] === "stop_loss" || start[1] === "max_buys") continue;
    let text = "", open = 0;
    let line = lines[index].slice(start[0].length);
    for (;;) {
      for (const token of tokenizeLine(line)) {
        if (token.kind === "comment") continue;
        if (token.text === "(" || token.text === "[") open += 1;
        if (token.text === ")" || token.text === "]") open -= 1;
        text += token.text;
      }
      if (open <= 0 || index + 1 >= lines.length) break;
      index += 1;
      line = ` ${lines[index].trimStart()}`;
    }
    found.set(start[1], text.trim());
  }
  return found;
}

/** 같은 조건이면 카드의 글을 넣든 값의 글을 넣든 같은 글을 돌려주는 함수. */
export function conditionReader(source: string): (text: string) => string {
  const names = definitions(source);
  const known = new Map<string, string | null>();
  const unfold = (text: string): string | null => {
    let out = "";
    for (const token of tokenizeLine(text)) {
      if (token.kind === "space" || token.text === "(" || token.text === ")") continue;
      const value = token.kind === "name" ? names.get(token.text) : undefined;
      const piece = value === undefined ? token.text : read(token.text, value);
      if (piece === null || out.length + piece.length > LONGEST) return null;
      out += piece;
    }
    return out;
  };
  const read = (name: string, value: string): string | null => {
    if (!known.has(name)) {
      known.set(name, null); // 자기 자신을 부르는 틀린 코드에서 멈춘다.
      known.set(name, unfold(value));
    }
    return known.get(name)!;
  };
  return (text) => unfold(text) ?? text.replace(/[\s()]/g, "");
}
