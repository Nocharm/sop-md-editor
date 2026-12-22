// App strings (menu, dialogs, local pages) in en and ko — the app follows the Windows display language. Pure: no electron import.

export type AppLang = "en" | "ko";

const EN = {
  "app.name": "SOP Markdown Editor",
  "menu.file": "File",
  "menu.server-address": "Server address…",
  "menu.sign-out": "Sign out",
  "menu.quit": "Quit",
  "menu.edit": "Edit",
  "menu.view": "View",
  "menu.reload": "Reload",
  "menu.zoom-in": "Zoom in",
  "menu.zoom-out": "Zoom out",
  "menu.zoom-reset": "Actual size",
  "menu.full-screen": "Full screen",
  "menu.dev-tools": "Developer tools",
  "menu.help": "Help",
  "menu.about": "About",
  "menu.check-updates": "Check for updates",
  "menu.restart-to-update": "Restart to update",
  "edit.undo": "Undo",
  "edit.redo": "Redo",
  "edit.cut": "Cut",
  "edit.copy": "Copy",
  "edit.paste": "Paste",
  "edit.select-all": "Select all",
  "update.up-to-date": "You already have the latest version.",
  "update.available": "A new version was found and is downloading. Help > Restart to update appears when it is ready.",
  "update.ready": "An update is ready. Use Help > Restart to update.",
  "update.failed": "The update check did not finish. Try again later.",
  "about.detail": "Version {version}\nServer: {server}",
  "about.no-server": "not set",
  "about.ok": "OK",
  "about.memory-only": "This PC cannot encrypt the sign-in, so it lasts only until the app closes.",
  "sign-out.incomplete": "Sign-out did not finish: this PC may still keep your sign-in. Close the app, open it again and sign out once more.",
  "setup.title": "Server address",
  "setup.intro": "Enter the address of the SOP Markdown Editor server. Ask your administrator if you do not know it.",
  "setup.label": "Address",
  "setup.placeholder": "http://host:port",
  "setup.hint": "http or https with the host and, if needed, the port — no path.",
  "setup.save": "Save and restart",
  "setup.cancel": "Cancel",
  "setup.invalid": "This is not a server address. Use the form http://host:port.",
  "setup.save-failed": "The address could not be saved. Try again.",
  "offline.title": "Cannot reach the server",
  "offline.message": "The app could not open {server}. Check the network, then try again.",
  "offline.retry": "Try again",
  "offline.change-server": "Server address…",
} as const;

export type MessageKey = keyof typeof EN;

const KO: Record<MessageKey, string> = {
  "app.name": "SOP Markdown Editor",
  "menu.file": "파일",
  "menu.server-address": "서버 주소…",
  "menu.sign-out": "로그아웃",
  "menu.quit": "끝내기",
  "menu.edit": "편집",
  "menu.view": "보기",
  "menu.reload": "다시 읽기",
  "menu.zoom-in": "확대",
  "menu.zoom-out": "축소",
  "menu.zoom-reset": "원래 크기",
  "menu.full-screen": "전체 화면",
  "menu.dev-tools": "개발 도구",
  "menu.help": "도움말",
  "menu.about": "정보",
  "menu.check-updates": "업데이트 확인",
  "menu.restart-to-update": "다시 시작해 업데이트",
  "edit.undo": "실행 취소",
  "edit.redo": "다시 실행",
  "edit.cut": "잘라내기",
  "edit.copy": "복사",
  "edit.paste": "붙여넣기",
  "edit.select-all": "모두 선택",
  "update.up-to-date": "이미 최신 버전입니다.",
  "update.available": "새 버전을 찾아 내려받는 중입니다. 준비되면 도움말 > 다시 시작해 업데이트가 나타납니다.",
  "update.ready": "업데이트가 준비되었습니다. 도움말 > 다시 시작해 업데이트를 누르세요.",
  "update.failed": "업데이트 확인을 마치지 못했습니다. 잠시 뒤 다시 해 보세요.",
  "about.detail": "버전 {version}\n서버: {server}",
  "about.no-server": "정하지 않음",
  "about.ok": "확인",
  "about.memory-only": "이 PC에서는 로그인을 암호화해 둘 수 없어, 앱을 닫으면 다시 로그인해야 합니다.",
  "sign-out.incomplete": "로그아웃을 마치지 못했습니다. 이 PC에 로그인이 남아 있을 수 있습니다. 앱을 닫았다가 다시 열고 한 번 더 로그아웃하세요.",
  "setup.title": "서버 주소",
  "setup.intro": "SOP Markdown Editor 서버의 주소를 넣으세요. 모르면 관리자에게 물어보세요.",
  "setup.label": "주소",
  "setup.placeholder": "http://호스트:포트",
  "setup.hint": "http 또는 https, 호스트와 필요하면 포트까지 — 경로 없이.",
  "setup.save": "저장하고 다시 시작",
  "setup.cancel": "취소",
  "setup.invalid": "서버 주소가 아닙니다. http://호스트:포트 꼴로 넣으세요.",
  "setup.save-failed": "주소를 저장하지 못했습니다. 다시 해 보세요.",
  "offline.title": "서버에 닿지 않습니다",
  "offline.message": "{server}를 열지 못했습니다. 네트워크를 확인한 뒤 다시 시도하세요.",
  "offline.retry": "다시 시도",
  "offline.change-server": "서버 주소…",
};

export const MESSAGES: Record<AppLang, Record<MessageKey, string>> = { en: EN, ko: KO };

/** Windows display language (app.getLocale) → app language. Korean in any region is ko, everything else en */
export function pickLang(locale: string): AppLang {
  return locale.toLowerCase().startsWith("ko") ? "ko" : "en";
}

export function formatMessage(lang: AppLang, key: MessageKey, vars: Record<string, string> = {}): string {
  return MESSAGES[lang][key].replace(/\{(\w+)\}/g, (whole, name: string) => vars[name] ?? whole);
}
