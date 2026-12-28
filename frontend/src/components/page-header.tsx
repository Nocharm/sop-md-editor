// 화면 머리 — 작은 경로 → 큰 제목 → 메타 줄 → 오른쪽 단추 자리(설계 6.6). 목록 · 문서 · 편집 · 비교 · 관리가 같이 쓴다.
// 긴 제목은 줄을 바꿔 감싸고 단추 자리를 덮지 않는다 — 자리가 모자라면 단추 줄이 아래로 내려간다.
import Link from "next/link";
import { Fragment, type ReactNode } from "react";

import { useT } from "@/lib/i18n";
import { askReturn } from "@/lib/screen-fold";

export interface PageCrumb {
  label: string;
  href?: string;
  testId?: string;
}

export interface PageHeaderProps {
  crumbs?: PageCrumb[];
  title: ReactNode;
  meta?: ReactNode;
  actions?: ReactNode;
  testId?: string;
}

export function PageHeader({ crumbs, title, meta, actions, testId }: PageHeaderProps) {
  const t = useT();
  return (
    <header data-testid={testId} className="flex flex-col gap-1.5">
      {crumbs && crumbs.length > 0 ? (
        <nav aria-label={t("page-header.crumbs")} className="print:hidden">
          <ol className="flex flex-wrap items-center gap-1.5 text-xs text-ink-3">
            {crumbs.map((crumb, index) => (
              <Fragment key={index}>
                {index > 0 ? <li aria-hidden="true" className="text-ink-4">/</li> : null}
                <li className="min-w-0 [overflow-wrap:anywhere]">
                  {/* 목록으로 돌아가면 보던 데서 잇는다 — 굴리는 것은 목록의 일이다(screen-fold watchList) */}
                  {crumb.href ? (
                    <Link href={crumb.href} scroll={crumb.href !== "/"} onClick={crumb.href === "/" ? askReturn : undefined} data-testid={crumb.testId} className="hover:text-ink hover:underline">
                      {crumb.label}
                    </Link>
                  ) : (
                    <span data-testid={crumb.testId}>{crumb.label}</span>
                  )}
                </li>
              </Fragment>
            ))}
          </ol>
        </nav>
      ) : null}
      <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
        <div className="min-w-0 flex-[1_1_24rem]">
          <h1 className="text-[28px] leading-tight font-semibold tracking-tight [overflow-wrap:anywhere]">{title}</h1>
          {meta ? <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-ink-3">{meta}</div> : null}
        </div>
        {actions ? <div className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-2">{actions}</div> : null}
      </div>
    </header>
  );
}
