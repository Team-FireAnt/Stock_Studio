import { theme } from "@/lib/settings";

// 지표의 색 아홉 가지(FE-CHART-16)와 테마의 색.
// 앞의 셋(주황, 보라, 청록)은 처음 켜는 이동평균 5·20·60의 색이고, 색을 가려 보기 어려운 눈에도 구분된다.

export type ColorName = "orange" | "purple" | "teal" | "yellow" | "green" | "pink" | "blue" | "red" | "gray";

export const LINE_COLORS: Record<ColorName, { label: string; dark: string; light: string }> = {
  orange: { label: "주황", dark: "#ff9b4a", light: "#d9730d" },
  purple: { label: "보라", dark: "#a98bff", light: "#7a4bd0" },
  teal: { label: "청록", dark: "#3cc6d8", light: "#0b8396" },
  yellow: { label: "노랑", dark: "#f4d35e", light: "#a07400" },
  green: { label: "초록", dark: "#5fce86", light: "#1f8a4c" },
  pink: { label: "분홍", dark: "#ff8fb8", light: "#c2357a" },
  blue: { label: "파랑", dark: "#6fa8ff", light: "#1c62d6" },
  red: { label: "빨강", dark: "#ff6b6b", light: "#cc2032" },
  gray: { label: "회색", dark: "#aab1bd", light: "#5f6a78" },
};
export const COLOR_NAMES = Object.keys(LINE_COLORS) as ColorName[];

// Alchemy의 색 이름이 내는 값(언어 명세 3.7). 어두운 바탕에서는 그대로 쓰면 안 보이는 색이 있어 테마의 색으로 바꾼다.
const LANGUAGE_COLORS: Record<string, { dark: string; light: string }> = {
  "#e53935": LINE_COLORS.red,
  "#fb8c00": LINE_COLORS.orange,
  "#fdd835": LINE_COLORS.yellow,
  "#43a047": LINE_COLORS.green,
  "#1e88e5": LINE_COLORS.blue,
  "#8e24aa": LINE_COLORS.purple,
  "#757575": LINE_COLORS.gray,
  "#212121": { dark: "#dfe3ea", light: "#212121" },
};

/** 색의 이름, 언어의 색, `#RRGGBB`를 지금 테마에서 쓸 색으로 바꾼다. */
export function resolveColor(color: string, fallback: ColorName = "orange"): string {
  const mode = theme.get();
  if (!color) return LINE_COLORS[fallback][mode];
  const named = LINE_COLORS[color as ColorName] ?? LANGUAGE_COLORS[color.toLowerCase()];
  return named ? named[mode] : color;
}

export interface Palette {
  surface: string; page: string; border: string; borderStrong: string;
  text: string; soft: string; muted: string; faint: string;
  inverse: string; inverseText: string; control: string;
  up: string; down: string; green: string; orange: string; chartLine: string; onTone: string;
  font: string;
}

let cached: { mode: string; palette: Palette } | null = null;

export function palette(): Palette {
  const mode = theme.get();
  if (cached?.mode === mode) return cached.palette;
  const style = getComputedStyle(document.documentElement);
  const read = (name: string) => style.getPropertyValue(name).trim();
  const next: Palette = {
    surface: read("--surface"), page: read("--page"), border: read("--border"), borderStrong: read("--border-strong"),
    text: read("--text"), soft: read("--text-soft"), muted: read("--muted"), faint: read("--faint"),
    inverse: read("--inverse"), inverseText: read("--inverse-text"), control: read("--control"),
    up: read("--up"), down: read("--down"), green: read("--green"), orange: read("--orange"),
    chartLine: mode === "dark" ? "#b4bcc7" : "#465160",
    onTone: mode === "dark" ? "#14161b" : "#ffffff",
    font: read("--font"),
  };
  if (next.surface) cached = { mode, palette: next };
  return next;
}

/** `#rrggbb`에 투명도를 준다. */
export function fade(color: string, alpha: number): string {
  if (!/^#[0-9a-f]{6}$/i.test(color)) return color;
  return color + Math.round(Math.max(0, Math.min(1, alpha)) * 255).toString(16).padStart(2, "0");
}
