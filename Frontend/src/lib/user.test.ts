import { describe, expect, it } from "vitest";
import { loginPath, safeNext } from "./user";

describe("로그인한 뒤 돌아갈 곳", () => {
  it("우리 화면의 주소는 그대로 쓴다", () => {
    expect(safeNext("/backtests/12?trade=3")).toBe("/backtests/12?trade=3");
    expect(safeNext("/stock/990010?order=buy#top")).toBe("/stock/990010?order=buy#top");
    expect(safeNext(null)).toBe("/");
  });
  it("로그인 단추는 지금 보던 화면을 적어 보낸다", () => {
    expect(loginPath({ pathname: "/stock/990010", search: "?order=buy" })).toBe("/login?next=%2Fstock%2F990010%3Forder%3Dbuy");
  });
  it("로그인 화면에서 다시 눌러도 가려던 곳을 잃지 않는다", () => {
    expect(loginPath({ pathname: "/signup", search: "?next=%2Fmy" })).toBe("/login?next=%2Fmy");
    expect(loginPath({ pathname: "/login", search: "" })).toBe("/login");
  });
  it("다른 사이트로 가는 주소는 홈으로 바꾼다", () => {
    for (const next of ["https://evil.example", "//evil.example", "/\\evil.example", "/\t/evil.example", "/\n/evil.example", "\\\\evil.example", "/.//evil.example", "javascript:alert(1)", "http://"]) {
      expect(safeNext(next), JSON.stringify(next)).toBe("/");
    }
  });
});
