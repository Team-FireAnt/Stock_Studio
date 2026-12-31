const INITIALS = [..."ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"];

/** "미리내반도체" → "ㅁㄹㄴㅂㄷㅊ". 한글이 아닌 글자는 그대로 둔다. */
export function initialsOf(text: string): string {
  return [...text].map((letter) => {
    const code = letter.charCodeAt(0) - 0xac00;
    return code >= 0 && code < 11172 ? INITIALS[Math.floor(code / 588)] : letter;
  }).join("");
}

export function isInitials(text: string): boolean {
  return text.length > 0 && [...text].every((letter) => INITIALS.includes(letter));
}

/** 찾은 글자가 이름의 어디인지. 굵게 보여 줄 때 쓴다. 없으면 null. */
export function matchRange(name: string, query: string): [from: number, to: number] | null {
  const needle = query.trim().toLowerCase();
  if (!needle) return null;
  const direct = name.toLowerCase().indexOf(needle);
  if (direct >= 0) return [direct, direct + needle.length];
  if (!isInitials(needle)) return null;
  const found = initialsOf(name).indexOf(needle);
  return found >= 0 ? [found, found + needle.length] : null;
}

/** 이름 뒤에 붙일 조사만. 받침이 있으면 앞의 것, 없으면 뒤의 것. */
export function particle(word: string, withFinal: string, withoutFinal: string): string {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  if (code >= 0 && code < 11172) return code % 28 === 0 ? withoutFinal : withFinal;
  return withoutFinal;
}

export const josa = (word: string, withFinal: string, withoutFinal: string): string => word + particle(word, withFinal, withoutFinal);

/** "이름"을. 전략처럼 사용자가 붙인 이름에 쓴다. */
export const quoted = (word: string, withFinal: string, withoutFinal: string): string => `"${word}"${particle(word, withFinal, withoutFinal)}`;
