export interface DiffLine { kind: "same" | "add" | "remove"; text: string; before: number | null; after: number | null }

/** 두 코드를 줄마다 견준다. 줄 번호는 1부터다. */
export function diffLines(before: string, after: string): DiffLine[] {
  const a = before.replace(/\n+$/, "").split("\n");
  const b = after.replace(/\n+$/, "").split("\n");
  // 가장 긴 공통 줄의 길이. 전략은 길어야 몇백 줄이라 표를 그대로 만든다.
  const width = b.length + 1;
  const table = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      table[i * width + j] = a[i] === b[j] ? table[(i + 1) * width + j + 1] + 1 : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
    }
  }
  const lines: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      lines.push({ kind: "same", text: a[i], before: i + 1, after: j + 1 });
      i += 1;
      j += 1;
    } else if (j >= b.length || (i < a.length && table[(i + 1) * width + j] >= table[i * width + j + 1])) {
      lines.push({ kind: "remove", text: a[i], before: i + 1, after: null });
      i += 1;
    } else {
      lines.push({ kind: "add", text: b[j], before: null, after: j + 1 });
      j += 1;
    }
  }
  return lines;
}

/** 바뀐 줄과 그 둘레의 몇 줄만 남긴다. 건너뛴 자리는 null이다. */
export function trimDiff(lines: DiffLine[], around = 1): (DiffLine | null)[] {
  const near = lines.map((_, index) => lines.slice(Math.max(0, index - around), index + around + 1).some((line) => line.kind !== "same"));
  const kept: (DiffLine | null)[] = [];
  lines.forEach((line, index) => {
    if (near[index]) kept.push(line);
    else if (kept.length && kept.at(-1) !== null && near.indexOf(true, index) >= 0) kept.push(null);
  });
  return kept;
}
