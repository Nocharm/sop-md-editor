// 내 정보 — 이름 · 로그인 id · 부서 · 관리자인지. 직원 명단에서 온 것이라 여기서 고치지 않는다. Keycloak으로 들어왔으면 로그아웃, dev 모드면 그 자리에 개발 사용자 고르기.
"use client";

import { useState } from "react";

import { DevUserSelect } from "@/components/dev-user-select";
import { Button } from "@/components/ui/button";
import { IconTile } from "@/components/ui/icon-tile";
import { Icon } from "@/components/ui/icons";
import { Modal } from "@/components/ui/modal";
import { Tag } from "@/components/ui/tag";
import type { Me } from "@/lib/api-me";
import { displayPersonNameForLang, pickDepartmentName } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useSignOut, type SignOut } from "@/lib/sign-out";
import { useLoginId } from "@/lib/signed-in-user";
import { useHasTabText } from "@/lib/use-leave-warning";

export function MyInfo({ me }: { me: Me }) {
  const t = useT();
  const [lang] = useLang();
  const signOut = useSignOut();
  const department = pickDepartmentName({ name: me.department, name_ko: me.korean_dept }, lang);
  return (
    <div className="flex flex-col items-start gap-2.5 px-4.5 py-4">
      <div className="flex w-full flex-wrap items-center gap-x-3 gap-y-2">
        <IconTile name="person" />
        <div className="min-w-0">
          <p data-testid="settings-name" className="text-base font-semibold [overflow-wrap:anywhere]">
            {displayPersonNameForLang(me, lang)}
          </p>
          <p data-testid="settings-login-id" className="font-mono text-[12.5px] text-ink-3 [overflow-wrap:anywhere]">
            {me.login_id}
          </p>
        </div>
        {me.is_sysadmin ? (
          <Tag tone="accent" icon="admin" testId="settings-admin" className="ml-auto">
            {t("settings.me.admin")}
          </Tag>
        ) : null}
      </div>
      {department ? (
        <p data-testid="settings-my-dept" className="flex items-center gap-1.5 text-sm">
          <Icon name="building" className="size-3.5 text-ink-3" />
          {department}
        </p>
      ) : null}
      <p className="text-[12.5px] text-ink-3">{t("settings.me.from-list")}</p>
      {me.auth_mode === "dev" ? <DevUserSelect testId="settings-dev-user" /> : null}
      {signOut ? <SignOutButton signOut={signOut} /> : null}
    </div>
  );
}

function SignOutButton({ signOut }: { signOut: SignOut }) {
  const t = useT();
  const hasTabText = useHasTabText(useLoginId());
  const [isAsking, setIsAsking] = useState(false);
  const close = () => setIsAsking(false);
  return (
    <>
      <Button size="sm" data-testid="settings-sign-out" onClick={() => (hasTabText ? setIsAsking(true) : void signOut())}>
        <Icon name="sign-out" className="size-3.5" />
        {t("settings.sign-out")}
      </Button>
      {isAsking ? (
        <Modal
          title={t("settings.sign-out")}
          onClose={close}
          testId="settings-sign-out-ask"
          footer={
            <>
              <Button data-testid="settings-sign-out-cancel" onClick={close}>
                {t("common.cancel")}
              </Button>
              <Button variant="primary" data-testid="settings-sign-out-confirm" onClick={() => void signOut()}>
                {t("settings.sign-out")}
              </Button>
            </>
          }
        >
          <p className="text-sm">{t("settings.sign-out.ask")}</p>
        </Modal>
      ) : null}
    </>
  );
}
