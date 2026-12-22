// Cannot-connect page: fills its text from window.smdeLocal (local-preload); Try again asks the main process to open the server again, Server address… opens the address page.
"use strict";

(function startOfflinePage() {
  const local = window.smdeLocal;
  if (!local || typeof local !== "object" || !local.messages) return; // opened outside the app — nothing to talk to

  document.documentElement.lang = local.lang;
  document.title = local.messages["app.name"] || document.title;
  for (const element of document.querySelectorAll("[data-text]")) {
    element.textContent = local.messages[element.dataset.text] || "";
  }

  const message = local.messages["offline.message"] || "";
  // textContent, never innerHTML — the address is text the person typed
  document.getElementById("offline-message").textContent = message.replace(/\{server\}/g, local.server || "");

  const retry = document.getElementById("offline-retry");
  retry.addEventListener("click", () => {
    retry.disabled = true; // the main process loads the server or this page again
    local.retry();
  });
  document.getElementById("offline-change-server").addEventListener("click", () => local.openSetup());
  retry.focus();
})();
