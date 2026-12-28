// 왼쪽 막대(56px, 모든 화면) — 앱 표시(버전은 툴팁) · 문서 목록 · 관리(관리자만), 아래에 물음표(그 화면의 매뉴얼 절 · 튜토리얼) · 설정과 "나" 메뉴(이름 · 버전 · 설정 · dev 사용자 고르기). 언어와 색을 고르는 것은 설정 화면이다(설계 §15 S30).
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { DevUserSelect } from "@/components/dev-user-select";
import { HelpMenu } from "@/components/tutorial/help-menu";
import { buttonClass } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { displayPersonNameForLang } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { getManualHref, MANUAL_PATH } from "@/lib/manual";
import { askReturn } from "@/lib/screen-fold";
import { useIsDesktop } from "@/lib/use-is-desktop";
import { useMe } from "@/lib/use-me";

const ITEM_CLASS = "flex size-10 items-center justify-center rounded-md text-ink-2 hover:bg-hover hover:text-ink";
const CURRENT_CLASS = "bg-accent-soft text-accent-soft-ink hover:bg-accent-soft hover:text-accent-soft-ink";

interface RailTipProps {
  label: string;
  children: ReactNode;
  isSuppressed?: boolean; // 연 메뉴 위에 겹치지 않게 — 메뉴가 열린 동안 연 단추에 포커스가 남아 상자가 뜬다
}

/** 아이콘만 있는 항목의 설명 상자 — 호버 · 글쇠로 왔을 때 오른쪽에(title 대신 보이는 상자). 마우스로 누른 뒤 남은 포커스에는 뜨지 않는다. 뜻은 항목의 aria-label이 말해 상자는 aria-hidden */
function RailTip({ label, children, isSuppressed = false }: RailTipProps) {
  if (isSuppressed) return <span className="relative flex">{children}</span>;
  return (
    <span className="group relative flex">
      {children}
      <span
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 left-full z-50 ml-2 -translate-y-1/2 rounded-md bg-primary px-2 py-1 text-xs whitespace-nowrap text-on-primary opacity-0 transition-opacity group-hover:opacity-100 group-has-[:focus-visible]:opacity-100"
      >
        {label}
      </span>
    </span>
  );
}

interface RailLinkProps {
  href: string;
  icon: IconName;
  label: string;
  testId: string;
  isCurrent: boolean;
  isReturn?: boolean; // 문서에서 목록으로 — 경로의 "문서"와 같게 보던 데서 잇는다
}

function RailLink({ href, icon, label, testId, isCurrent, isReturn = false }: RailLinkProps) {
  return (
    <RailTip label={label}>
      <Link href={href} scroll={!isReturn} onClick={isReturn ? askReturn : undefined} data-testid={testId} aria-label={label} aria-current={isCurrent ? "page" : undefined} className={`${ITEM_CLASS} ${isCurrent ? CURRENT_CLASS : ""}`}>
        <Icon name={icon} className="size-[18px]" />
      </Link>
    </RailTip>
  );
}

export function Rail() {
  const t = useT();
  const [lang] = useLang();
  const { me, error } = useMe();
  const pathname = usePathname();

  const myName = me ? displayPersonNameForLang(me, lang) : null; // 직원 행이 아직 없으면 name이 ""라 로그인 id까지 내려간다
  const version = t("app.version", { version: process.env.APP_VERSION ?? "" });
  const isDesktop = useIsDesktop();
  const isManualPath = pathname === MANUAL_PATH;
  const isAdminPath = pathname.startsWith("/admin");
  const isDocumentsPath = pathname === "/" || pathname.startsWith("/documents");

  return (
    <nav data-testid="rail" aria-label={t("rail.label")} className="sticky top-0 z-30 flex h-screen w-14 shrink-0 flex-col items-center gap-1 border-r border-rail-line bg-rail py-3 print:hidden">
      <RailTip label={`${t("app.name")} ${version}`}>
        <span data-testid="rail-mark" className="mb-3 flex size-9 items-center justify-center rounded-md bg-primary text-sm font-bold text-on-primary select-none">
          S
        </span>
      </RailTip>
      <RailLink href="/" icon="document" label={t("rail.documents")} testId="rail-documents" isCurrent={isDocumentsPath} isReturn={pathname !== "/"} />
      {me?.is_sysadmin ? <RailLink href="/admin" icon="admin" label={t("rail.admin")} testId="rail-admin" isCurrent={isAdminPath} /> : null}
      <span className="flex-1" />
      <Menu
        testId="rail-help-menu"
        label={t("rail.help")}
        placement="right"
        align="end"
        panelClassName="w-72 p-1.5"
        trigger={(props) => (
          <RailTip label={t("rail.help")} isSuppressed={props["aria-expanded"]}>
            <button {...props} type="button" data-testid="rail-help" aria-label={t("rail.help")} className={`${ITEM_CLASS} ${isManualPath ? CURRENT_CLASS : ""}`}>
              <Icon name="help" className="size-[18px]" />
            </button>
          </RailTip>
        )}
      >
        {/* 앱은 창이 하나라 새 탭이 없다 — 그 창에서 열고 뒤로 돌아온다 */}
        {(close) => <HelpMenu manualHref={getManualHref(pathname)} isManualPath={isManualPath} isNewTab={!isDesktop && !isManualPath} onClose={close} />}
      </Menu>
      <RailLink href="/settings" icon="settings" label={t("settings.title")} testId="rail-settings" isCurrent={pathname.startsWith("/settings")} />
      <Menu
        testId="rail-me-menu"
        label={t("rail.me")}
        placement="right"
        align="end"
        panelClassName="w-64 p-3"
        trigger={(props) => (
          <RailTip label={myName ?? t("rail.me")} isSuppressed={props["aria-expanded"]}>
            <button {...props} type="button" data-testid="rail-me" aria-label={t("rail.me")} className={ITEM_CLASS}>
              <Icon name="person" className="size-[18px]" />
            </button>
          </RailTip>
        )}
      >
        {(close) => (
          <div className="flex flex-col gap-3">
            <div className="flex flex-col">
              <span data-testid="rail-user" className="font-medium [overflow-wrap:anywhere]">
                {myName ?? (error ? t("rail.me.error") : t("rail.me.loading"))}
              </span>
              <span data-testid="rail-version" className="text-xs text-ink-3">
                {t("app.name")} {version}
              </span>
            </div>
            <Link href="/settings" data-testid="rail-me-settings" onClick={close} className={buttonClass("secondary", "sm")}>
              <Icon name="settings" className="size-3.5" />
              {t("settings.title")}
            </Link>
            {me?.auth_mode === "dev" ? <DevUserSelect testId="rail-dev-user" /> : null}
          </div>
        )}
      </Menu>
    </nav>
  );
}
