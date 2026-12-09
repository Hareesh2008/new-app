"use strict";

import { apiFetch, withLoading } from "/static/js/api.js";
import { el, showError, trapFocus } from "/static/js/ui.js";

/**
 * Initialize Detective Bot floating drawer with focus trap and form pre-fill.
 */
export function initDetectiveBot({ getUser, onNavigate, onPrefillForm }) {
  const drawer = document.getElementById("bot-drawer");
  const openBtn = document.getElementById("btn-open-bot");
  const heroBtn = document.getElementById("hero-open-bot");
  const closeBtn = document.getElementById("btn-close-bot");
  const form = document.getElementById("bot-chat-form");
  const input = document.getElementById("bot-input");
  const submitBtn = document.getElementById("bot-submit-btn");
  const log = document.getElementById("bot-chat-log");
  const typing = document.getElementById("bot-typing");

  let releaseTrap = null;

  function closeDrawer() {
    drawer.classList.add("hidden");
    if (releaseTrap) {
      releaseTrap();
      releaseTrap = null;
    }
  }

  function openDrawer() {
    drawer.classList.remove("hidden");
    releaseTrap = trapFocus(drawer, closeDrawer);
    input.focus();
  }

  openBtn.addEventListener("click", openDrawer);
  if (heroBtn) heroBtn.addEventListener("click", openDrawer);
  closeBtn.addEventListener("click", closeDrawer);

  document.querySelectorAll(".bot-prompt-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      input.value = chip.textContent;
      input.focus();
    });
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!getUser()) {
      showError("Please sign in to chat with Detective Bot.");
      closeDrawer();
      onNavigate("auth");
      return;
    }

    const msg = input.value.trim();
    if (msg.length < 3) return;
    log.appendChild(el("div", "bot-bubble bot-bubble--user", msg));
    typing.classList.remove("hidden");

    await withLoading(submitBtn, async () => {
      try {
        const res = await apiFetch("/api/chat/detective", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: msg }),
        });
        log.appendChild(el("div", "bot-bubble", `${res.mode_label}: ${res.reply}`));
        if (res.prefill) {
          onPrefillForm(res.prefill, msg);
        }
        if (res.candidate_matches && res.candidate_matches.length) {
          res.candidate_matches.forEach((cm) => {
            log.appendChild(
              el(
                "div",
                "bot-bubble",
                `Possible match: ${cm.name} (${cm.location.replace(/_/g, " ")}) — ${Math.round(cm.score * 100)}%`
              )
            );
          });
        }
        input.value = "";
        log.scrollTop = log.scrollHeight;
      } catch (err) {
        showError(err.message);
      } finally {
        typing.classList.add("hidden");
      }
    });
  });
}
