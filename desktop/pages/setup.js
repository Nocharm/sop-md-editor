// Server address page: fills its text from window.smdeLocal (local-preload), saves the typed address through the main process — which tidies it, writes the user setting and restarts the app.
"use strict";

(function startSetupPage() {
  const local = window.smdeLocal;
  if (!local || typeof local !== "object" || !local.messages) return; // opened outside the app — nothing to talk to

  document.documentElement.lang = local.lang;
  document.title = local.messages["app.name"] || document.title;
  for (const element of document.querySelectorAll("[data-text]")) {
    element.textContent = local.messages[element.dataset.text] || "";
  }

  const form = document.getElementById("setup-form");
  const input = document.getElementById("setup-server");
  const error = document.getElementById("setup-error");
  const save = document.getElementById("setup-save");
  const cancel = document.getElementById("setup-cancel");

  input.placeholder = local.messages["setup.placeholder"] || "";
  if (local.server) {
    input.value = local.server;
    cancel.hidden = false; // a server is set: Cancel goes back to it
  }
  input.focus();

  function showError(key) {
    error.textContent = local.messages[key] || "";
    error.hidden = false;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;
    save.disabled = true;
    try {
      const result = await local.saveServer(input.value);
      // On success the app restarts, so only a refusal comes back here
      if (!result || !result.ok) showError(result && result.reason === "invalid" ? "setup.invalid" : "setup.save-failed");
    } catch (failure) {
      console.warn("server address not saved", failure instanceof Error ? failure.name : typeof failure);
      showError("setup.save-failed");
    } finally {
      save.disabled = false;
    }
  });

  cancel.addEventListener("click", () => local.retry());
})();
