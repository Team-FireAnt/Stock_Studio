import { readWord } from '../../editor/chips';

const TEXT = String.raw`"(?:[^"\\\n]|\\.)*"`;
const NAME = String.raw`[\p{L}_][\p{L}\p{N}_]*`;
/**
 * 코드를 앞에서부터 훑으며 찾는 것들. 먼저 맞은 것이 그 글자를 가져가므로 따옴표 안의 // 나 주석 안의 따옴표에 속지 않는다.
 * 종목과 시각을 적은 글자, 제목으로 바뀔 전략 이름은 찾기만 하고 버린다.
 */
const PARTS = new RegExp(
  [
    String.raw`//(?<comment>.*)`,
    String.raw`\b(?:stock|theme|between_time)\s*\((?:${TEXT}|[^"()])*\)|[!=]=\s*${TEXT}|^[ \t]*strategy\s+${TEXT}`,
    `(?<text>${TEXT})`,
    String.raw`^[ \t]*fn\s+(?<fn>${NAME}\s*\([^)]*)\)`,
    String.raw`^[ \t]*(?:signal\s+)?(?!(?:name|text|color|by)\b)(?<name>${NAME})\s*=(?!=)`,
  ].join('|'),
  'gmu',
);

/** 코드에 사람이 적은 글(차트와 알림의 글자, 주석)과 지은 이름. 코드를 공유하면 남이 그대로 읽는다 */
export function writtenIn(source: string): { texts: string[]; names: string[] } {
  const texts = new Set<string>();
  const names = new Set<string>();
  for (const { groups } of source.matchAll(PARTS)) {
    const { comment, text, fn, name } = groups!;
    const words = comment?.trim() ?? (text && readWord('text', text)) ?? '';
    if (/[\p{L}\p{N}]/u.test(words)) texts.add(words); // 줄만 그은 주석은 글이 아니다
    // 한 글자 이름은 말해 주는 것이 없다
    for (const one of (fn ?? name ?? '').split(/[(,]/)) if (one.trim().length > 1) names.add(one.trim());
  }
  return { texts: [...texts], names: [...names] };
}
