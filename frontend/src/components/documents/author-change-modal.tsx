// 작성자 넘기기 창 — 직원을 찾아 한 사람을 고른다. 거절(작성자도 관리자도 아님 · 판이 draft가 아님)은 서버가 한다.
"use client";

import { useRef, useState } from "react";

import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { changeAuthor, searchEmployees, type DocLang, type Employee } from "@/lib/api-documents";
import { displayPersonName } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { displayDepartmentForLang } from "@/lib/review-model";

interface AuthorChangeModalProps {
  revisionId: number;
  lang: DocLang;
  onClose: () => void;
  onChanged: () => void;
}

export function AuthorChangeModal({ revisionId, lang, onClose, onChanged }: AuthorChangeModalProps) {
  const t = useT();
  const [uiLang] = useLang();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Employee[]>([]);
  const [searchedQuery, setSearchedQuery] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [isHandingOver, setIsHandingOver] = useState(false);
  const latestQuery = useRef(""); // 늦게 온 앞 글자의 답이 지금 글자의 결과를 덮지 않게

  async function handleQueryChange(next: string) {
    setQuery(next);
    latestQuery.current = next;
    if (!next.trim()) {
      setResults([]);
      setSearchedQuery(null);
      return;
    }
    try {
      const found = await searchEmployees(next.trim());
      if (next !== latestQuery.current) return;
      setResults(found);
      setSearchedQuery(next.trim());
      setError(null);
    } catch (caught) {
      setError(caught);
    }
  }

  async function handlePick(employee: Employee) {
    setIsHandingOver(true);
    setError(null);
    try {
      await changeAuthor(revisionId, lang, employee.login_id);
      onChanged();
      onClose();
    } catch (caught) {
      setError(caught);
      setIsHandingOver(false);
    }
  }

  return (
    <Modal title={t("author-change.title", { lang: t(`lang.${lang}`) })} onClose={onClose} testId="author-change-modal">
      <div className="flex flex-col gap-3 text-sm">
        <input
          data-testid="author-change-query"
          className="h-8 w-full rounded-md border border-line-2 bg-surface px-2"
          value={query}
          placeholder={t("author-change.search")}
          aria-label={t("author-change.search")}
          onChange={(event) => handleQueryChange(event.target.value)}
        />
        {results.length > 0 ? (
          <ul data-testid="author-change-results" className="divide-y divide-line rounded-md border border-line">
            {results.map((employee) => (
              <li key={employee.login_id}>
                <button
                  type="button"
                  data-testid={`author-change-pick-${employee.login_id}`}
                  disabled={isHandingOver}
                  onClick={() => handlePick(employee)}
                  className="flex w-full items-baseline gap-2 px-3 py-2 text-left hover:bg-hover disabled:opacity-50"
                >
                  <span>{displayPersonName(employee)}</span>
                  <span className="text-xs text-ink-3">{employee.login_id}</span>
                  <span className="flex-1" />
                  <span className="text-xs text-ink-3">{displayDepartmentForLang(employee, uiLang)}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        {searchedQuery !== null && results.length === 0 ? <p data-testid="author-change-empty" className="text-ink-3">{t("author-change.empty")}</p> : null}
        {error ? <p data-testid="author-change-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      </div>
    </Modal>
  );
}
