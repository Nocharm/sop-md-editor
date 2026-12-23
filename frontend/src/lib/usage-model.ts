// 사용량 화면의 셈(순수) — 날의 이름과 가로축, 사람 찾기, 부서 이름, 늘고 준 수. 센 수와 판정(견줄 수 있는지 · 활동의 단계 · 멈춘 문서)은 서버가 보낸 그대로다.
import type { UsageDepartment, UsagePerson, UsageTile } from "./api-usage";
import type { ChartColumn } from "./chart-model";
import { pickDepartmentName } from "./documents-model";
import type { Lang, Translate } from "./i18n-messages";

const MAX_TICKS = 7; // 가로축에 적는 날의 수 — 좁은 창에서도 서로 붙지 않게
const DAY_MS = 86_400_000;
const WEEKDAY: Record<Lang, Intl.DateTimeFormat> = {
  en: new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" }),
  ko: new Intl.DateTimeFormat("ko-KR", { weekday: "short", timeZone: "UTC" }),
};

// 서버가 준 KST 날짜를 UTC 자정으로 읽어 셈한다 — 브라우저의 시간대가 날을 옮기지 않게
function readDay(day: string): Date {
  return new Date(`${day}T00:00:00Z`);
}

/** "12-22 화" — 가장 긴 기간이 90일이라 해는 적지 않는다 */
export function describeDay(day: string, lang: Lang): string {
  return `${day.slice(5)} ${WEEKDAY[lang].format(readDay(day))}`;
}

/** end까지의 count일, 오래된 날부터 */
export function listDaysUntil(end: string, count: number): string[] {
  const last = readDay(end).getTime();
  return Array.from({ length: count }, (_, index) => new Date(last - (count - 1 - index) * DAY_MS).toISOString().slice(0, 10));
}

/** 가로축에 적을 날 — 한 주면 날마다, 길면 월요일마다(그래도 많으면 가장 가까운 월요일부터 걸러) */
export function pickTickDays(days: readonly string[]): ReadonlySet<string> {
  if (days.length <= MAX_TICKS) return new Set(days);
  const mondays = days.filter((day) => readDay(day).getUTCDay() === 1);
  const every = Math.ceil(mondays.length / MAX_TICKS);
  return new Set(mondays.filter((_, index) => (mondays.length - 1 - index) % every === 0));
}

export function buildDayColumns(daily: readonly { day: string; people: number }[], lang: Lang, t: Translate): ChartColumn[] {
  const ticks = pickTickDays(daily.map(({ day }) => day));
  return daily.map(({ day, people }) => ({
    key: day,
    value: people,
    name: describeDay(day, lang),
    text: t("usage.n.people", { n: people }),
    tick: ticks.has(day) ? day.slice(5) : undefined,
    isFaint: [0, 6].includes(readDay(day).getUTCDay()),
  }));
}

/** 앞 기간보다 늘고 준 수 — 견줄 기록이 없으면 null(칩을 두지 않는다) */
export function getChange({ count, before }: UsageTile): number | null {
  return before === null ? null : count - before;
}

export function formatChange(change: number): string {
  return change > 0 ? `+${change}` : change === 0 ? "±0" : String(change);
}

/** 이름(두 언어)이나 로그인 id에 찾는 말이 든 사람 */
export function filterPersons(persons: readonly UsagePerson[], query: string): UsagePerson[] {
  const needle = query.trim().toLowerCase();
  if (!needle) return [...persons];
  return persons.filter(({ person }) => [person.korean_name, person.name, person.login_id].some((text) => text.toLowerCase().includes(needle)));
}

/** 부서 이름 — 부서 표에서 사라진 부서면 코드, 부서가 없는 사람들이면 null */
export function displayDepartment(department: Pick<UsageDepartment, "dept_code" | "name" | "name_ko">, lang: Lang): string | null {
  return pickDepartmentName(department, lang) ?? department.dept_code;
}
