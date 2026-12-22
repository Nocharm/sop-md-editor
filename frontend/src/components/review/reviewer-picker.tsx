// 검토자 고르기 — 이름 · 로그인 ID로 찾아 한 사람씩, 또는 부서를 펴 그 안의 사람을 여럿. 부서는 사람을 고르는 빠른 길일 뿐이고(D32) 고른 사람만 검토자가 된다.
// 될 수 없는 사람(그 판의 작성자 등)은 저장할 때 서버가 거절한다 — 차수 창이 그 까닭을 보인다.
"use client";

import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import { listDepartments, searchEmployees, type Employee } from "@/lib/api-documents";
import type { ReviewPerson } from "@/lib/api-review";
import { displayPersonNameForLang } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { displayDepartmentForLang } from "@/lib/review-model";
import { useApiResource } from "@/lib/use-api-resource";

const MAX_DEPT_PEOPLE = 200; // 명 — 서버 한도(검토 계약). 아래 부서까지 한 번에 펴고, 더 있으면 이름으로 찾게 알린다
const FIELD_CLASS = "h-8 w-full min-w-0 rounded-md border border-line-2 bg-surface px-2 text-sm";
const LIST_CLASS = "max-h-44 divide-y divide-line overflow-auto rounded-md border border-line";

interface ReviewerPickerProps {
  reviewers: readonly ReviewPerson[]; // 넣은 차례
  onChange: (reviewers: ReviewPerson[]) => void;
}

function PersonLine({ employee }: { employee: Employee }) {
  const [lang] = useLang();
  return (
    <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2">
      <span className="[overflow-wrap:anywhere]">{displayPersonNameForLang(employee, lang)}</span>
      <span className="text-xs text-ink-3">{employee.login_id}</span>
      <span className="ml-auto text-xs text-ink-3 [overflow-wrap:anywhere]">{employee.department}</span>
    </span>
  );
}

interface DepartmentPeopleProps {
  pickedIds: ReadonlySet<string>;
  onToggle: (employee: Employee) => void;
}

function DepartmentPeople({ pickedIds, onToggle }: DepartmentPeopleProps) {
  const t = useT();
  const [lang] = useLang();
  const [deptCode, setDeptCode] = useState("");
  const departments = useApiResource("departments", listDepartments);
  const people = useApiResource(`department-people-${deptCode}`, async () => (deptCode ? searchEmployees("", { deptCode, limit: MAX_DEPT_PEOPLE }) : []));
  const loadError = departments.error ?? people.error;

  return (
    <div className="flex flex-col gap-1.5">
      <select data-testid="round-dept-select" aria-label={t("review.dept")} value={deptCode} onChange={(event) => setDeptCode(event.target.value)} className={FIELD_CLASS}>
        <option value="">{t("review.dept-placeholder")}</option>
        {(departments.data ?? []).map((dept) => (
          <option key={dept.dept_code} value={dept.dept_code}>
            {lang === "ko" && dept.name_ko ? dept.name_ko : dept.name}
          </option>
        ))}
      </select>
      {people.isLoading ? <p className="text-xs text-ink-3">{t("common.loading")}</p> : null}
      {deptCode && people.data?.length === 0 ? <p className="text-xs text-ink-3">{t("review.dept-none")}</p> : null}
      {people.data && people.data.length > 0 ? (
        <ul className={LIST_CLASS}>
          {people.data.map((employee) => (
            <li key={employee.login_id}>
              <label className="flex items-baseline gap-2 px-2.5 py-1.5 hover:bg-hover">
                <input
                  type="checkbox"
                  data-testid={`round-dept-person-${employee.login_id}`}
                  checked={pickedIds.has(employee.login_id)}
                  onChange={() => onToggle(employee)}
                />
                <PersonLine employee={employee} />
              </label>
            </li>
          ))}
        </ul>
      ) : null}
      {people.data?.length === MAX_DEPT_PEOPLE ? <p className="text-xs text-warn">{t("review.dept-capped", { n: MAX_DEPT_PEOPLE })}</p> : null}
      {loadError ? (
        <p role="alert" className="text-xs text-danger">
          {describeApiError(loadError, t)}
        </p>
      ) : null}
    </div>
  );
}

export function ReviewerPicker({ reviewers, onChange }: ReviewerPickerProps) {
  const t = useT();
  const [lang] = useLang();
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Employee[] | null>(null); // null = 찾지 않는 중
  const [searchError, setSearchError] = useState<unknown>(null);
  const [isDeptOpen, setIsDeptOpen] = useState(false);
  const searchRef = useRef<HTMLInputElement | null>(null);
  const latestQuery = useRef(""); // 늦게 온 앞 글자의 답이 지금 글자의 결과를 덮지 않게
  const pickedIds = new Set(reviewers.map((person) => person.login_id));

  async function handleQueryChange(next: string) {
    setQuery(next);
    const needle = next.trim();
    latestQuery.current = needle;
    setSearchError(null);
    if (!needle) {
      setFound(null);
      return;
    }
    try {
      const people = await searchEmployees(needle);
      if (needle === latestQuery.current) setFound(people);
    } catch (error) {
      if (needle === latestQuery.current) setSearchError(error);
    }
  }

  function remove(loginId: string) {
    onChange(reviewers.filter((person) => person.login_id !== loginId));
  }

  function toggle(employee: Employee) {
    if (pickedIds.has(employee.login_id)) remove(employee.login_id);
    else onChange([...reviewers, { korean_dept: "", ...employee }]); // 직원 찾기 답에는 부서 이름이 하나뿐이다
  }

  function handlePick(employee: Employee) {
    toggle(employee);
    void handleQueryChange("");
    searchRef.current?.focus(); // 누른 줄이 사라진다 — 다음 사람을 이어서 찾게
  }

  return (
    <div className="flex flex-col gap-1.5">
      <input
        ref={searchRef}
        data-testid="round-reviewer-search"
        value={query}
        placeholder={t("review.reviewer-search")}
        aria-label={t("review.reviewer-search")}
        onChange={(event) => void handleQueryChange(event.target.value)}
        className={FIELD_CLASS}
      />
      {found && found.length > 0 ? (
        <ul className={LIST_CLASS}>
          {found.map((employee) => {
            const isPicked = pickedIds.has(employee.login_id);
            return (
              <li key={employee.login_id}>
                <button
                  type="button"
                  data-testid={`round-reviewer-option-${employee.login_id}`}
                  disabled={isPicked}
                  onClick={() => handlePick(employee)}
                  className="flex w-full items-baseline gap-2 px-2.5 py-1.5 text-left hover:bg-hover disabled:opacity-50"
                >
                  <PersonLine employee={employee} />
                  {isPicked ? <span className="text-xs whitespace-nowrap">{t("review.reviewer-added")}</span> : null}
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
      {found?.length === 0 ? <p className="text-xs text-ink-3">{t("review.reviewer-none")}</p> : null}
      {searchError ? (
        <p role="alert" className="text-xs text-danger">
          {describeApiError(searchError, t)}
        </p>
      ) : null}
      {reviewers.length > 0 ? (
        <ul className="flex max-h-32 flex-wrap gap-1.5 overflow-auto">
          {reviewers.map((person) => {
            const name = displayPersonNameForLang(person, lang);
            const department = displayDepartmentForLang(person, lang);
            return (
              <li
                key={person.login_id}
                data-testid={`round-reviewer-${person.login_id}`}
                className="inline-flex max-w-full items-center gap-1 rounded-md border border-line-2 bg-sunken py-0.5 pr-0.5 pl-2 text-xs"
              >
                <span className="min-w-0 [overflow-wrap:anywhere]">{department ? `${name} · ${department}` : name}</span>
                <button
                  type="button"
                  data-testid={`round-reviewer-remove-${person.login_id}`}
                  aria-label={t("review.reviewer-remove", { name })}
                  onClick={() => remove(person.login_id)}
                  className="inline-flex size-5 shrink-0 items-center justify-center rounded-md text-sm text-ink-3 hover:bg-hover hover:text-ink"
                >
                  ×
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
      <Button size="sm" data-testid="round-dept-pick" aria-expanded={isDeptOpen} className="self-start" onClick={() => setIsDeptOpen((isOpen) => !isOpen)}>
        {t("review.pick-dept")}
      </Button>
      {isDeptOpen ? <DepartmentPeople pickedIds={pickedIds} onToggle={toggle} /> : null}
    </div>
  );
}
