import { describe, expect, it } from "vitest";
import { addDays, agoLabel, at, dayLabel, dayOf, momentLabel, shortDayName, timeLabel, weekdayOf } from "./clock";
import { matchRange, josa, quoted } from "./hangul";
import { barEnd, barLabel, belongs, periodKey } from "./intervals";

const DAY = "2026-12-30"; // 수요일

describe("한국 시각", () => {
  it("이 컴퓨터의 시간대와 상관없이 한국 시각으로 읽는다", () => {
    expect(at(DAY, 9)).toBe(Date.UTC(2026, 11, 30, 0) / 1000);
    expect(dayOf(at(DAY, 0))).toBe(DAY);
    expect(dayOf(at(DAY, 0) - 1)).toBe("2026-12-29");
    expect(timeLabel(at(DAY, 9, 31) + 5, true)).toBe("09:31:05");
    expect(momentLabel(at(DAY, 9, 31))).toBe("12-30 09:31");
  });
  it("날짜를 옮기고 요일을 붙인다", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(weekdayOf(DAY)).toBe(3);
    expect(dayLabel(DAY)).toBe("12월 30일 (수)");
    expect(dayLabel(DAY, true)).toBe("2026년 12월 30일 (수)");
    expect(shortDayName(DAY)).toBe("12-30 (수)");
  });
  it("지난 시간을 말로 적는다", () => {
    const now = at(DAY, 10);
    expect(agoLabel(now - 30, now)).toBe("방금");
    expect(agoLabel(now - 180, now)).toBe("3분 전");
    expect(agoLabel(now - 7_200, now)).toBe("2시간 전");
    expect(agoLabel(at("2026-12-29", 14, 2), now)).toBe("어제 14:02");
    expect(agoLabel(at("2026-12-03", 9), now)).toBe("12월 3일 09:00");
    expect(agoLabel(at("2025-12-03", 9), now)).toBe("2025년 12월 3일");
  });
});

describe("봉의 시각", () => {
  it("분봉은 끝난 시각으로 적고, 그 시각의 체결은 다음 봉에 든다", () => {
    expect(barEnd("1m", at(DAY, 9, 0))).toBe(at(DAY, 9, 1));
    expect(barEnd("1m", at(DAY, 9, 1) - 0.001)).toBe(at(DAY, 9, 1));
    expect(barEnd("5m", at(DAY, 9, 5))).toBe(at(DAY, 9, 10));
    expect(barEnd("60m", at(DAY, 9, 5))).toBe(at(DAY, 10));
    expect(barEnd("240m", at(DAY, 9, 5))).toBe(at(DAY, 12));
  });
  it("하루보다 긴 봉은 그 기간이 같으면 같은 봉이다", () => {
    expect(belongs("1w", at("2026-12-28", 20), at("2027-01-01", 9))).toBe(true); // 월요일과 금요일
    expect(belongs("1w", at("2026-12-28", 20), at("2026-12-27", 9))).toBe(false); // 앞 주의 일요일
    expect(belongs("1mo", at("2026-12-01", 20), at(DAY, 9))).toBe(true);
    expect(belongs("1y", at("2026-01-02", 20), at("2027-01-04", 9))).toBe(false);
    expect(periodKey("1d", at(DAY, 9))).toBe(periodKey("1d", at(DAY, 20)));
    expect(barEnd("1mo", at(DAY, 9))).toBe(at("2026-12-31", 20));
    expect(barEnd("1w", at(DAY, 9))).toBe(at("2027-01-01", 20));
  });
  it("봉의 이름", () => {
    expect([barLabel("5m"), barLabel("1d"), barLabel("1mo"), barLabel("tick")]).toEqual(["5분봉", "일봉", "월봉", "틱"]);
  });
});

describe("한글", () => {
  it("받침에 맞는 조사를 붙인다", () => {
    expect(josa("미리내반도체", "이", "가")).toBe("미리내반도체가");
    expect(josa("윤슬소재물산", "은", "는")).toBe("윤슬소재물산은");
    expect(quoted("20봉 평균", "을", "를")).toBe('"20봉 평균"을');
    expect(quoted("A", "을", "를")).toBe('"A"를');
  });
  it("이름의 일부와 초성으로 찾은 자리를 준다", () => {
    expect(matchRange("미리내반도체", "반도체")).toEqual([3, 6]);
    expect(matchRange("미리내반도체", "ㄴㅂㄷ")).toEqual([2, 5]);
    expect(matchRange("ABC전자", "abc")).toEqual([0, 3]);
    expect(matchRange("미리내반도체", "ㅋ")).toBeNull();
    expect(matchRange("미리내반도체", " ")).toBeNull();
  });
});
