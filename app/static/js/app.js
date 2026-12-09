"use strict";

import { apiFetch, withLoading } from "/static/js/api.js";
import { initDetectiveBot } from "/static/js/bot.js";
import {
  animateCounter,
  clearNode,
  createScoreRing,
  createStatusTimeline,
  debounce,
  el,
  evaluatePasswordStrength,
  formatAgentStage,
  prefersReducedMotion,
  renderEmptyState,
  showError,
  showSkeletons,
  showStatus,
  svgEl,
  trapFocus,
} from "/static/js/ui.js";

const DEMO_PASSWORDS = {
  student_a: "StudentA@123",
  student_b: "StudentB@123",
  admin: "AdminPass@123",
};

const state = {
  user: null,
  locations: [],
  categories: [],
  publicPage: 1,
  publicPageSize: 12,
  publicTotal: 0,
  dashStatusFilter: "",
  reportStep: 1,
  compressedPhotoFile: null,
  draftData: {},
  releaseModalTrap: null,
  pendingNext: null,
};

function isSafeInternalPath(path) {
  if (!path || typeof path !== "string") return false;
  const cleaned = path.trim();
  if (!cleaned.startsWith("/") || cleaned.startsWith("//") || cleaned.startsWith("/\\")) {
    return false;
  }
  if (cleaned.includes("\\") || cleaned.includes("@") || cleaned.includes(":")) {
    return false;
  }
  return true;
}

function pathToNavKey(path) {
  if (!path || path === "/") return state.user ? (state.user.role === "admin" ? "admin" : "dashboard") : "login";
  if (path === "/login") return "login";
  if (path === "/register") return "register";
  if (path === "/gallery") return "browse";
  if (path === "/report/lost") return "report-lost";
  if (path === "/report/found") return "report-found";
  if (path === "/dashboard" || path === "/matches" || path === "/notifications" || path === "/about" || path === "/how-it-works") {
    return "dashboard";
  }
  if (path === "/admin") return "admin";
  return state.user ? "dashboard" : "login";
}

function navKeyToPath(key) {
  const map = {
    login: "/login",
    register: "/register",
    auth: "/login",
    browse: "/gallery",
    "report-lost": "/report/lost",
    "report-found": "/report/found",
    dashboard: "/dashboard",
    admin: "/admin",
  };
  return map[key] || "/login";
}

/* Theme Management */
function applyTheme(theme) {
  const root = document.documentElement;
  const btn = document.getElementById("btn-theme-toggle");
  const lbl = document.getElementById("theme-label");
  if (theme === "dark") {
    root.setAttribute("data-theme", "dark");
    if (lbl) lbl.textContent = "Light";
    if (btn) btn.setAttribute("aria-pressed", "true");
  } else {
    root.setAttribute("data-theme", "light");
    if (lbl) lbl.textContent = "Dark";
    if (btn) btn.setAttribute("aria-pressed", "false");
  }
}

function initTheme() {
  const saved = localStorage.getItem("lfd_theme");
  if (saved === "dark" || saved === "light") {
    applyTheme(saved);
  } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    applyTheme("dark");
  } else {
    applyTheme("light");
  }
}

function toggleTheme() {
  const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
  localStorage.setItem("lfd_theme", next);
  applyTheme(next);
}

/* Auth UI Helpers */
function setAuthHeading(isReg) {
  const h = document.getElementById("auth-heading");
  const sub = document.getElementById("auth-subtitle");
  if (h) h.textContent = isReg ? "Create your campus account" : "Welcome back";
  if (sub) {
    sub.textContent = isReg
      ? "Register with your college email to report items and access AI matching."
      : "Sign in to access your Lost & Found Detective workspace.";
  }
}

function setFieldError(inputId, errId, msg) {
  const inp = document.getElementById(inputId);
  const err = document.getElementById(errId);
  if (inp) inp.setAttribute("aria-invalid", msg ? "true" : "false");
  if (err) {
    err.textContent = msg || "";
    err.classList.toggle("hidden", !msg);
  }
}

function showInlineBanner(id, message) {
  const node = document.getElementById(id);
  if (!node) return;
  if (message) {
    node.textContent = message;
    node.classList.remove("hidden");
  } else {
    node.textContent = "";
    node.classList.add("hidden");
  }
}

/* Navigation */
function redirectToLogin(intendedPath, message) {
  state.pendingNext = isSafeInternalPath(intendedPath) ? intendedPath : "/dashboard";
  showInlineBanner("auth-redirect-banner", message);
  const qs = `?next=${encodeURIComponent(state.pendingNext)}&msg=${encodeURIComponent(message)}`;
  window.history.pushState({}, "", `/login${qs}`);
  navigate("login", { skipPush: true, keepBanner: true });
}

function navigate(target, options = {}) {
  const drawer = document.getElementById("mobile-drawer");
  drawer.classList.add("hidden");
  document.getElementById("btn-hamburger").setAttribute("aria-expanded", "false");

  const isAuthTarget = target === "login" || target === "register" || target === "auth";

  // Logged-out users are strictly gated to Login / Register
  if (!state.user && !isAuthTarget) {
    const promptMap = {
      "report-lost": ["/report/lost", "Please log in to report a lost item"],
      "report-found": ["/report/found", "Please log in to report a found item"],
      browse: ["/gallery", "Please log in to browse campus items"],
      dashboard: ["/dashboard", "Please log in to view your dashboard"],
      admin: ["/admin", "Please log in as an administrator"],
    };
    const [intendedPath, promptMsg] = promptMap[target] || [
      "/dashboard",
      "Please sign in to continue",
    ];
    redirectToLogin(intendedPath, promptMsg);
    return;
  }

  // Logged-in users opening /login or /register go straight to Dashboard / Admin
  if (state.user && isAuthTarget) {
    const authedDefault = state.user.role === "admin" ? "admin" : "dashboard";
    navigate(authedDefault, { skipPush: options.skipPush });
    return;
  }

  let viewKey = target;
  if (isAuthTarget) {
    viewKey = "auth";
    const tabLogin = document.getElementById("tab-login");
    const tabReg = document.getElementById("tab-register");
    const isReg = target === "register";
    tabLogin.setAttribute("aria-selected", isReg ? "false" : "true");
    tabReg.setAttribute("aria-selected", isReg ? "true" : "false");
    document.getElementById("panel-login").classList.toggle("hidden", isReg);
    document.getElementById("panel-register").classList.toggle("hidden", !isReg);
    setAuthHeading(isReg);
    if (!options.keepBanner) {
      showInlineBanner("auth-redirect-banner", "");
    }
  } else if (target === "report-lost" || target === "report-found") {
    viewKey = "report";
    const typeSelect = document.getElementById("report-type");
    typeSelect.value = target === "report-found" ? "found" : "lost";
    document
      .getElementById("private-details-group")
      .classList.toggle("hidden", typeSelect.value !== "found");
    document.getElementById("report-success-screen").classList.add("hidden");
    document.getElementById("report-form").classList.remove("hidden");
    setReportStep(1);
  }

  if (!options.skipPush) {
    window.history.pushState({}, "", navKeyToPath(target));
  }

  document.querySelectorAll(".page-view").forEach((view) => {
    view.classList.toggle("hidden", view.id !== `view-${viewKey}`);
  });

  document.querySelectorAll(".nav-link").forEach((btn) => {
    const isCurrent = btn.dataset.nav === target;
    btn.classList.toggle("is-active", isCurrent);
    if (isCurrent) {
      btn.setAttribute("aria-current", "page");
    } else {
      btn.removeAttribute("aria-current");
    }
  });

  if (viewKey === "browse") {
    loadPublicItems();
  } else if (viewKey === "dashboard") {
    loadDashboard();
  } else if (viewKey === "admin") {
    if (state.user.role !== "admin") {
      showError("Administrator access required.");
      navigate("dashboard");
      return;
    }
    loadAdminDashboard();
  }
}

function switchDashSubPanel(subKey) {
  ["overview", "reports", "notifications", "activity"].forEach((k) => {
    document.getElementById(`dash-panel-${k}`).classList.toggle("hidden", k !== subKey);
  });
  document.querySelectorAll(".dash-sub-btn").forEach((btn) => {
    const active = btn.dataset.dash === subKey;
    btn.classList.toggle("btn--primary", active);
    btn.classList.toggle("btn--ghost", !active);
  });
}

/* Metadata & Auth State */
function populateSelect(id, values, allLabel = null) {
  const select = document.getElementById(id);
  if (!select) return;
  clearNode(select);
  if (allLabel) {
    const opt = el("option", "", allLabel);
    opt.value = "";
    select.appendChild(opt);
  }
  values.forEach((v) => {
    const opt = el("option", "", v.replace(/_/g, " "));
    opt.value = v;
    select.appendChild(opt);
  });
}

async function loadMeta() {
  const meta = await apiFetch("/api/meta");
  state.locations = meta.locations || [];
  state.categories = meta.categories || [];

  const modeBadge = document.getElementById("ai-mode-badge");
  modeBadge.textContent = meta.mode_label || "Local mode";
  modeBadge.className = meta.ai_enhanced ? "badge badge--success" : "badge badge--neutral";

  populateSelect("filter-category", state.categories, "All");
  populateSelect("filter-location", state.locations, "All");
  populateSelect("dash-category", state.categories, "All");
  populateSelect("dash-location", state.locations, "All");
  populateSelect("report-category", state.categories);
  populateSelect("report-location", state.locations);
}

function updateUserUI() {
  const statusEl = document.getElementById("user-status-text");
  const avatarEl = document.getElementById("user-avatar");
  const userPill = document.getElementById("nav-user-pill");
  const loginBtn = document.getElementById("nav-login-btn");
  const regBtn = document.getElementById("nav-register-btn");
  const dashBtn = document.getElementById("nav-dashboard-btn");
  const browseBtn = document.getElementById("nav-browse-btn");
  const lostBtn = document.getElementById("nav-lost-btn");
  const foundBtn = document.getElementById("nav-found-btn");
  const demoBtn = document.getElementById("btn-load-demo");
  const logoutBtn = document.getElementById("btn-logout");
  const adminBtn = document.getElementById("nav-admin-btn");

  const mobileAdmin = document.getElementById("mobile-admin-btn");
  const mobileDash = document.getElementById("mobile-dashboard-btn");
  const mobileBrowse = document.getElementById("mobile-browse-btn");
  const mobileLost = document.getElementById("mobile-lost-btn");
  const mobileFound = document.getElementById("mobile-found-btn");
  const mobileDemo = document.getElementById("mobile-demo-btn");
  const mobileLogin = document.getElementById("mobile-login-btn");
  const mobileReg = document.getElementById("mobile-register-btn");
  const mobileLogout = document.getElementById("mobile-logout-btn");
  const bottomNav = document.getElementById("mobile-bottom-nav");
  const botFab = document.getElementById("btn-open-bot");

  const isAuthed = Boolean(state.user);

  [dashBtn, browseBtn, lostBtn, foundBtn, demoBtn, userPill, logoutBtn].forEach((node) => {
    if (node) node.classList.toggle("hidden", !isAuthed);
  });
  [mobileDash, mobileBrowse, mobileLost, mobileFound, mobileDemo, mobileLogout].forEach((node) => {
    if (node) node.classList.toggle("hidden", !isAuthed);
  });
  [loginBtn, regBtn, mobileLogin, mobileReg].forEach((node) => {
    if (node) node.classList.toggle("hidden", isAuthed);
  });
  if (bottomNav) bottomNav.classList.toggle("hidden", !isAuthed);
  if (botFab) botFab.classList.toggle("hidden", !isAuthed);

  if (state.user) {
    const displayName = state.user.full_name || state.user.username;
    statusEl.textContent = state.user.username;
    avatarEl.textContent = displayName.slice(0, 1).toUpperCase();
    const isAdmin = state.user.role === "admin";
    adminBtn.classList.toggle("hidden", !isAdmin);
    mobileAdmin.classList.toggle("hidden", !isAdmin);

    const welcomeTitle = document.getElementById("dash-welcome-title");
    const rolePill = document.getElementById("dash-role-pill");
    if (welcomeTitle) welcomeTitle.textContent = `Welcome back, ${displayName}`;
    if (rolePill) {
      rolePill.textContent = isAdmin ? "Administrator Workspace" : "Student Workspace";
    }
    refreshUnreadCount();
  } else {
    adminBtn.classList.add("hidden");
    mobileAdmin.classList.add("hidden");
    document.getElementById("nav-unread-badge").classList.add("hidden");
    document.getElementById("bot-drawer").classList.add("hidden");
  }
}

async function refreshUnreadCount() {
  if (!state.user) return;
  try {
    const res = await apiFetch("/api/notifications/unread-count");
    const badge = document.getElementById("nav-unread-badge");
    badge.textContent = String(res.unread);
    badge.classList.toggle("hidden", res.unread <= 0);
  } catch {
    // ignore non-critical badge refresh failure
  }
}

async function refreshSession() {
  try {
    state.user = await apiFetch("/api/auth/me");
  } catch {
    state.user = null;
  }
  updateUserUI();
}

function renderFoundItemCard(item) {
  const card = el("article", "card card--interactive");
  if (item.has_image && (item.report_type === "found" || state.user)) {
    const box = el("div", "media-box");
    const img = document.createElement("img");
    img.src = `/api/items/${item.id}/image`;
    img.loading = "lazy";
    img.alt = `Photo of ${item.name} (${item.colour} ${item.category})`;
    box.appendChild(img);
    card.appendChild(box);
  }
  card.appendChild(el("h3", "", item.name));
  card.appendChild(
    el("span", "badge badge--neutral", `${item.report_type.toUpperCase()} · ${item.status}`)
  );
  const dateLabel = item.event_time ? new Date(item.event_time).toLocaleDateString() : "";
  card.appendChild(
    el(
      "p",
      "text-sm mt-8",
      `${item.category} · ${item.colour} · ${item.location.replace(/_/g, " ")}${dateLabel ? ` · ${dateLabel}` : ""}`
    )
  );
  card.appendChild(el("p", "text-sm text-muted", item.description));
  return card;
}

/* Authenticated Directory Browse */
async function loadPublicItems() {
  if (!state.user) return;
  const grid = document.getElementById("public-items-grid");
  showSkeletons(grid, 3);

  const params = new URLSearchParams({
    report_type: document.getElementById("filter-type").value,
    page: String(state.publicPage),
    page_size: String(state.publicPageSize),
  });
  const cat = document.getElementById("filter-category").value;
  const col = document.getElementById("filter-colour").value.trim();
  const loc = document.getElementById("filter-location").value;
  const kw = document.getElementById("filter-search").value.trim();
  if (cat) params.set("category", cat);
  if (col) params.set("colour", col);
  if (loc) params.set("location", loc);
  if (kw) params.set("search", kw);

  try {
    const data = await apiFetch(`/api/items/public?${params.toString()}`);
    state.publicTotal = data.total;
    document.getElementById("pagination-info").textContent =
      `Page ${data.page} (${data.total} item(s))`;
    document.getElementById("btn-prev-page").disabled = data.page <= 1;
    document.getElementById("btn-next-page").disabled =
      data.page * data.page_size >= data.total;

    if (!data.items.length) {
      renderEmptyState(
        grid,
        "No matching listings",
        "Try clearing search filters or load the demo scenario.",
        "Load Demo Data",
        () => document.getElementById("btn-load-demo").click()
      );
      return;
    }

    clearNode(grid);
    data.items.forEach((item) => {
      grid.appendChild(renderFoundItemCard(item));
    });
  } catch (err) {
    showError(err.message);
  }
}

/* Report Stepper, Draft Autosave & Photo Compression */
function setReportStep(stepNum) {
  state.reportStep = stepNum;
  [1, 2, 3].forEach((n) => {
    document.getElementById(`report-step-${n}`).classList.toggle("hidden", n !== stepNum);
  });
  const fill = document.getElementById("report-progress-fill");
  if (fill) {
    fill.style.width = `${Math.round((stepNum / 3) * 100)}%`;
  }
  document.querySelectorAll(".stepper__item").forEach((btn) => {
    const n = Number(btn.dataset.step);
    const active = n === stepNum;
    btn.classList.toggle("is-active", active);
    btn.classList.toggle("is-complete", n < stepNum);
    if (active) {
      btn.setAttribute("aria-current", "step");
    } else {
      btn.removeAttribute("aria-current");
    }
  });
  if (stepNum === 3) {
    renderReviewSummary();
  }
}

function validateStep1() {
  const form = document.getElementById("report-form");
  const checks = [
    ["report-name", "report-name-err", form.name.value.trim().length >= 2, "Enter an item name (min 2 chars)."],
    ["report-colour", "report-colour-err", form.colour.value.trim().length >= 2, "Specify a primary colour."],
    ["report-time", "report-time-err", Boolean(form.event_time.value), "Select date and time."],
    ["report-contact", "report-contact-err", form.contact_preference.value.trim().length >= 3, "Provide a contact preference."],
    ["report-description", "report-desc-err", form.description.value.trim().length >= 5, "Enter at least 5 characters."],
  ];
  let valid = true;
  checks.forEach(([inputId, errId, ok, msg]) => {
    setFieldError(inputId, errId, ok ? "" : msg);
    if (!ok) valid = false;
  });
  return valid;
}

function saveDraftInMemory() {
  const form = document.getElementById("report-form");
  state.draftData = {
    report_type: form.report_type.value,
    name: form.name.value,
    category: form.category.value,
    colour: form.colour.value,
    brand: form.brand.value,
    location: form.location.value,
    event_time: form.event_time.value,
    contact_preference: form.contact_preference.value,
    description: form.description.value,
  };
  document.getElementById("draft-saved-badge").textContent = "Draft saved";
}

function renderReviewSummary() {
  const form = document.getElementById("report-form");
  const box = document.getElementById("report-review-summary");
  clearNode(box);
  const pairs = [
    ["Report Type", form.report_type.value.toUpperCase()],
    ["Item Name", form.name.value],
    ["Category", form.category.value],
    ["Colour", form.colour.value],
    ["Brand", form.brand.value || "Not provided"],
    ["Campus Location", form.location.value.replace(/_/g, " ")],
    ["Date & Time", form.event_time.value || "Not set"],
    ["Description", form.description.value],
    ["Photo", state.compressedPhotoFile ? state.compressedPhotoFile.name : "None attached"],
  ];
  pairs.forEach(([k, v]) => {
    const p = el("p", "text-sm");
    p.appendChild(el("strong", "", `${k}: `));
    p.appendChild(document.createTextNode(String(v)));
    box.appendChild(p);
  });

  const guidance = document.getElementById("report-context-guidance");
  const hints = [];
  if (!form.brand.value.trim()) hints.push("Adding brand helps narrow matches.");
  if (form.description.value.trim().split(/\s+/).length < 6) {
    hints.push("More descriptive words improve TF-IDF matching.");
  }
  if (hints.length) {
    guidance.textContent = `Smart Assistant Tip: ${hints.join(" ")}`;
    guidance.classList.remove("hidden");
  } else {
    guidance.classList.add("hidden");
  }
}

function handlePhotoSelection(file) {
  if (!file) return;
  const allowed = ["image/jpeg", "image/png", "image/webp"];
  if (!allowed.includes(file.type)) {
    showError("Unsupported file type. Choose JPEG, PNG, or WEBP.");
    return;
  }
  const previewWrap = document.getElementById("photo-preview-wrap");
  const preview = document.getElementById("photo-preview");
  const info = document.getElementById("photo-meta-info");

  const reader = new FileReader();
  reader.onload = () => {
    const img = new Image();
    img.onload = () => {
      const maxDim = 1024;
      let w = img.width;
      let h = img.height;
      if (w > maxDim || h > maxDim) {
        const scale = maxDim / Math.max(w, h);
        w = Math.round(w * scale);
        h = Math.round(h * scale);
      }
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      canvas.getContext("2d").drawImage(img, 0, 0, w, h);
      canvas.toBlob(
        (blob) => {
          if (!blob) return;
          const compressed = new File([blob], "upload.jpg", { type: "image/jpeg" });
          state.compressedPhotoFile = compressed;
          preview.src = URL.createObjectURL(blob);
          previewWrap.classList.remove("hidden");
          info.textContent = `Compressed: ${w}x${h}px · ${Math.round(compressed.size / 1024)} KB`;
        },
        "image/jpeg",
        0.85
      );
    };
    img.src = String(reader.result);
  };
  reader.readAsDataURL(file);
}

/* Match Detail Modal & Single-Question Verification Wizard */
function closeMatchModal() {
  document.getElementById("match-modal-backdrop").classList.add("hidden");
  if (state.releaseModalTrap) {
    state.releaseModalTrap();
    state.releaseModalTrap = null;
  }
}

async function openMatchModal(matchId) {
  const backdrop = document.getElementById("match-modal-backdrop");
  const body = document.getElementById("match-modal-body");
  clearNode(body);
  backdrop.classList.remove("hidden");
  state.releaseModalTrap = trapFocus(backdrop, closeMatchModal);

  try {
    const m = await apiFetch(`/api/matches/${matchId}`);
    const topBar = el("div", "card__header");
    topBar.appendChild(createScoreRing(m.total_score, m.confidence_label));
    topBar.appendChild(
      el(
        "span",
        m.analysis_mode === "AI-enhanced" ? "badge badge--success" : "badge badge--neutral",
        m.analysis_mode || "Local mode"
      )
    );
    body.appendChild(topBar);

    const whyCard = el("div", "banner banner--info");
    whyCard.textContent = m.why_matched || "";
    body.appendChild(whyCard);
    body.appendChild(
      el("p", "text-sm text-muted", `Suggested pickup desk: ${m.suggested_pickup_point || "Campus Desk"}`)
    );

    const photos = el("div", "two-col mt-16");
    [
      ["Lost Report", m.lost_item],
      ["Found Report", m.found_item],
    ].forEach(([lbl, item]) => {
      const col = el("div", "card");
      col.appendChild(el("h3", "", lbl));
      if (item) {
        if (item.has_image) {
          const box = el("div", "media-box");
          const img = document.createElement("img");
          img.src = `/api/items/${item.id}/image`;
          img.loading = "lazy";
          img.alt = `Photo of ${item.name}`;
          box.appendChild(img);
          col.appendChild(box);
        }
        col.appendChild(el("strong", "", item.name));
        col.appendChild(el("p", "text-sm text-muted", `${item.colour} ${item.category} · ${item.location.replace(/_/g, " ")}`));
        col.appendChild(el("p", "text-sm", item.description || ""));
      }
      photos.appendChild(col);
    });
    body.appendChild(photos);

    const factors = el("div", "mt-16");
    factors.appendChild(el("h3", "", "Per-Factor Similarity Breakdown"));
    const pendingBars = [];
    (m.reasons || []).forEach((r) => {
      const pct = Math.round(r.score * 100);
      const row = el("div", "factor-bar");
      const head = el("div", "factor-bar__head");
      head.appendChild(el("span", "", `${r.factor.toUpperCase()} (weight ${r.weight})`));
      head.appendChild(el("span", "", `${pct}%`));
      row.appendChild(head);
      const track = el("div", "factor-bar__track");
      const fill = el("div", "factor-bar__fill");
      fill.style.width = prefersReducedMotion() ? `${pct}%` : "0%";
      pendingBars.push([fill, `${pct}%`]);
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el("p", "text-xs text-muted mt-4", r.reason));
      factors.appendChild(row);
    });
    body.appendChild(factors);

    if (!prefersReducedMotion()) {
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          pendingBars.forEach(([fill, target]) => {
            fill.style.width = target;
          });
        });
      });
    }

    const actions = el("div", "btn-group mt-16");
    const claimBtn = el("button", "btn btn--primary", "This is mine — Verify Ownership");
    claimBtn.type = "button";
    claimBtn.addEventListener("click", async () => {
      closeMatchModal();
      await startVerificationWizard(m.id);
    });
    actions.appendChild(claimBtn);
    body.appendChild(actions);

    document.getElementById("btn-close-modal").focus();
  } catch (err) {
    showError(err.message);
  }
}

async function startVerificationWizard(matchId) {
  const workspace = document.getElementById("claim-workspace");
  const body = document.getElementById("claim-workspace-body");
  clearNode(body);
  workspace.classList.remove("hidden");

  try {
    const claim = await apiFetch(`/api/claims/match/${matchId}`, { method: "POST" });
    if (claim.is_locked) {
      body.appendChild(
        el(
          "p",
          "banner banner--warn",
          "Locked after 3 failed attempts. Escalated to administrator review."
        )
      );
      return;
    }

    const questions = claim.questions || [];
    const collected = {};
    let qIndex = 0;

    function renderQuestionStep() {
      clearNode(body);
      const progress = el("div", "progress-track");
      const fill = el("div", "progress-track__fill");
      fill.style.width = `${Math.round(((qIndex + 1) / Math.max(1, questions.length)) * 100)}%`;
      progress.appendChild(fill);
      body.appendChild(progress);

      const header = el("div", "card__header");
      header.appendChild(
        el("span", "badge badge--info", `Question ${qIndex + 1} of ${questions.length}`)
      );
      header.appendChild(
        el("span", "badge badge--neutral", `Attempts: ${claim.attempts} / ${claim.max_attempts}`)
      );
      body.appendChild(header);

      const q = questions[qIndex];
      const field = el("div", "field");
      const inputId = `wizard-ans-${q.id}`;
      const label = el("label", "field__label", q.prompt);
      label.setAttribute("for", inputId);
      const input = document.createElement("input");
      input.id = inputId;
      input.className = "field__control";
      input.type = "text";
      input.required = true;
      input.value = collected[q.id] || "";
      field.appendChild(label);
      field.appendChild(input);
      body.appendChild(field);

      const btns = el("div", "btn-group");
      if (qIndex > 0) {
        const backBtn = el("button", "btn btn--secondary", "Back");
        backBtn.type = "button";
        backBtn.addEventListener("click", () => {
          collected[q.id] = input.value.trim();
          qIndex -= 1;
          renderQuestionStep();
        });
        btns.appendChild(backBtn);
      }

      if (qIndex < questions.length - 1) {
        const nextBtn = el("button", "btn btn--primary", "Next Question");
        nextBtn.type = "button";
        nextBtn.addEventListener("click", () => {
          if (!input.value.trim()) {
            showError("Please enter an answer before continuing.");
            return;
          }
          collected[q.id] = input.value.trim();
          qIndex += 1;
          renderQuestionStep();
        });
        btns.appendChild(nextBtn);
      } else {
        const submitBtn = el("button", "btn btn--primary", "Submit Answers");
        submitBtn.type = "button";
        submitBtn.addEventListener("click", async () => {
          if (!input.value.trim()) {
            showError("Please enter an answer before submitting.");
            return;
          }
          collected[q.id] = input.value.trim();
          await withLoading(submitBtn, async () => {
            const res = await apiFetch(`/api/claims/${claim.claim_id}/verify`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ answers: collected }),
            });
            clearNode(body);
            const outcomeClass =
              res.outcome === "verified"
                ? "banner banner--success success-pop"
                : res.outcome === "needs_admin_review"
                ? "banner banner--warn"
                : "banner banner--error";
            body.appendChild(el("div", outcomeClass, `${res.outcome.toUpperCase()}: ${res.reason}`));
            showStatus(`Verification result: ${res.outcome}`);
            await loadDashboard();
          });
        });
        btns.appendChild(submitBtn);
      }
      body.appendChild(btns);
      input.focus();
    }

    if (questions.length) {
      renderQuestionStep();
      workspace.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth" });
    }
  } catch (err) {
    showError(err.message);
  }
}

/* Dashboard */
function renderDashChips() {
  const chipsBox = document.getElementById("dash-active-chips");
  clearNode(chipsBox);
  const filters = [
    ["Keyword", document.getElementById("dash-keyword").value.trim()],
    ["Category", document.getElementById("dash-category").value],
    ["Colour", document.getElementById("dash-colour").value.trim()],
    ["Location", document.getElementById("dash-location").value],
    ["Status", state.dashStatusFilter],
  ];
  filters.forEach(([label, val]) => {
    if (val) {
      chipsBox.appendChild(el("span", "chip", `${label}: ${val}`));
    }
  });
}

function renderAuditList(container, logs, limit = null) {
  const subset = limit ? logs.slice(0, limit) : logs;
  if (!subset.length) {
    renderEmptyState(container, "No agent events yet", "Submit a report to see multi-agent logs.");
    return;
  }
  clearNode(container);
  subset.forEach((entry) => {
    const row = el("div", "list-row");
    row.appendChild(el("span", "badge badge--info", entry.agent_name));
    row.appendChild(el("strong", "", ` ${formatAgentStage(entry)}`));
    const ts = entry.created_at ? new Date(entry.created_at).toLocaleString() : "";
    if (ts) row.appendChild(el("span", "text-xs text-muted", ` · ${ts}`));
    row.appendChild(el("p", "text-sm text-muted mt-8", entry.details));
    container.appendChild(row);
  });
}

async function loadDashboard() {
  if (!state.user) return;
  const matchesBox = document.getElementById("matches-list");
  showSkeletons(matchesBox, 2);
  renderDashChips();

  const params = new URLSearchParams({
    sort_by: document.getElementById("dash-sort").value || "score",
  });
  const kw = document.getElementById("dash-keyword").value.trim();
  const cat = document.getElementById("dash-category").value;
  const col = document.getElementById("dash-colour").value.trim();
  const loc = document.getElementById("dash-location").value;
  if (kw) params.set("keyword", kw);
  if (cat) params.set("category", cat);
  if (col) params.set("colour", col);
  if (loc) params.set("location", loc);
  if (state.dashStatusFilter) params.set("status", state.dashStatusFilter);

  try {
    const [myItems, matches, claims, notifications, prefs, reminders, logs] = await Promise.all([
      apiFetch("/api/items/mine"),
      apiFetch(`/api/matches?${params.toString()}`),
      apiFetch("/api/claims/mine"),
      apiFetch("/api/notifications"),
      apiFetch("/api/notifications/preferences"),
      apiFetch("/api/items/reminders"),
      apiFetch("/api/audit-logs"),
    ]);

    animateCounter(
      document.getElementById("dash-stat-lost"),
      myItems.filter((i) => i.report_type === "lost").length
    );
    animateCounter(
      document.getElementById("dash-stat-found"),
      myItems.filter((i) => i.report_type === "found").length
    );
    animateCounter(document.getElementById("dash-stat-matches"), matches.length);
    animateCounter(
      document.getElementById("dash-stat-recovered"),
      myItems.filter((i) => i.status === "RECOVERED").length
    );

    document.getElementById("pref-in-app").checked = prefs.notify_in_app;
    document.getElementById("pref-email").checked = prefs.notify_email;

    const remBox = document.getElementById("reminders-banner");
    clearNode(remBox);
    if (reminders.length) {
      remBox.classList.remove("hidden");
      remBox.appendChild(el("strong", "", `Still looking for '${reminders[0].name}'? `));
      const cBtn = el("button", "btn btn--secondary", "Yes, keep active");
      cBtn.type = "button";
      cBtn.addEventListener("click", async () => {
        await apiFetch(`/api/items/${reminders[0].id}/confirm-active`, { method: "POST" });
        showStatus("Confirmed report is active.");
        await loadDashboard();
      });
      remBox.appendChild(cBtn);
    } else {
      remBox.classList.add("hidden");
    }

    if (!matches.length) {
      renderEmptyState(
        matchesBox,
        "No matches yet",
        "Adjust filters or report your item so our 7 AI agents can match it.",
        "Report Lost Item",
        () => navigate("report-lost")
      );
    } else {
      clearNode(matchesBox);
      matches.forEach((m) => {
        const row = el("div", "list-row");
        const head = el("div", "card__header");
        head.appendChild(createScoreRing(m.total_score, m.confidence_label));
        head.appendChild(
          el(
            "span",
            m.analysis_mode === "AI-enhanced" ? "badge badge--success" : "badge badge--neutral",
            m.analysis_mode || "Local mode"
          )
        );
        row.appendChild(head);

        const pair = el("div", "match-item-pair");
        const previewItem = m.found_item?.has_image ? m.found_item : m.lost_item;
        if (previewItem && previewItem.has_image) {
          const thumbBox = el("div", "media-box media-box--thumb");
          const img = document.createElement("img");
          img.src = `/api/items/${previewItem.id}/image`;
          img.loading = "lazy";
          img.alt = `Photo of ${previewItem.name}`;
          thumbBox.appendChild(img);
          pair.appendChild(thumbBox);
        }

        const info = el("div", "");
        info.appendChild(
          el(
            "strong",
            "",
            `Lost "${m.lost_item ? m.lost_item.name : m.lost_item_id}" ↔ Found "${m.found_item ? m.found_item.name : m.found_item_id}"`
          )
        );
        info.appendChild(el("p", "text-sm text-muted mt-4", m.why_matched || ""));
        pair.appendChild(info);
        row.appendChild(pair);

        const btns = el("div", "btn-group mt-12");
        const detBtn = el("button", "btn btn--secondary", "Match Details");
        detBtn.type = "button";
        detBtn.addEventListener("click", () => openMatchModal(m.id));
        btns.appendChild(detBtn);
        if (!m.claim_status || m.claim_status === "REJECTED" || m.claim_status === "PENDING") {
          const clmBtn = el("button", "btn btn--primary", "This is mine");
          clmBtn.type = "button";
          clmBtn.addEventListener("click", () => startVerificationWizard(m.id));
          btns.appendChild(clmBtn);
        } else {
          btns.appendChild(el("span", "badge badge--info", `Claim: ${m.claim_status}`));
        }
        row.appendChild(btns);
        matchesBox.appendChild(row);
      });
    }

    const itemsBox = document.getElementById("my-items-list");
    if (!myItems.length) {
      renderEmptyState(itemsBox, "No reports submitted", "Create your first lost or found report.");
    } else {
      clearNode(itemsBox);
      myItems.forEach((it) => {
        const row = el("div", "list-row");
        row.appendChild(el("strong", "", `${it.name} (${it.report_type.toUpperCase()}) `));
        row.appendChild(el("span", "badge badge--neutral", it.status));
        row.appendChild(el("p", "text-sm text-muted mt-4", `${it.category} · ${it.colour} · ${it.location.replace(/_/g, " ")}`));
        row.appendChild(createStatusTimeline(it.status));
        itemsBox.appendChild(row);
      });
    }

    const claimsBox = document.getElementById("my-claims-list");
    if (!claims.length) {
      renderEmptyState(claimsBox, "No active claims", "Start verification from a suggested match.");
    } else {
      clearNode(claimsBox);
      claims.forEach((c) => {
        const row = el("div", "list-row");
        row.appendChild(el("strong", "", `Claim #${c.id} (Match #${c.match_id}) `));
        row.appendChild(el("span", "badge badge--neutral", c.status));
        row.appendChild(el("p", "text-sm text-muted mt-4", `Attempts: ${c.attempts}/3 · Locked: ${c.is_locked ? "Yes" : "No"}`));
        if (c.handover_code) {
          row.appendChild(
            el(
              "p",
              "banner banner--info",
              `Pickup: ${c.pickup_point} (${c.handover_slot}) · Code: ${c.handover_code}`
            )
          );
        }
        const btns = el("div", "btn-group");
        if (c.status === "VERIFIED") {
          const slotInput = document.createElement("input");
          slotInput.type = "text";
          slotInput.className = "field__control";
          slotInput.value = "Tomorrow 14:00-15:00";
          slotInput.setAttribute("aria-label", `Pickup slot for claim ${c.id}`);
          const hBtn = el("button", "btn btn--secondary", "Schedule Handover");
          hBtn.type = "button";
          hBtn.addEventListener("click", async () => {
            await withLoading(hBtn, async () => {
              await apiFetch(`/api/claims/${c.id}/handover`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ handover_slot: slotInput.value.trim() }),
              });
              showStatus("Safe handover scheduled and one-time code issued.");
              await loadDashboard();
            });
          });
          btns.appendChild(slotInput);
          btns.appendChild(hBtn);
        }
        if (c.status === "VERIFIED" || c.status === "HANDOVER") {
          const codeInput = document.createElement("input");
          codeInput.type = "text";
          codeInput.className = "field__control";
          codeInput.placeholder = "Enter handover code";
          codeInput.setAttribute("aria-label", `Handover code for claim ${c.id}`);
          const rBtn = el("button", "btn btn--primary", "Confirm Recovery");
          rBtn.type = "button";
          rBtn.addEventListener("click", async () => {
            try {
              await withLoading(rBtn, async () => {
                await apiFetch(`/api/claims/${c.id}/recover`, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ handover_code: codeInput.value.trim() }),
                });
                showStatus(`Claim #${c.id} marked RECOVERED!`);
                await loadDashboard();
              });
            } catch (err) {
              showError(err.message);
            }
          });
          btns.appendChild(codeInput);
          btns.appendChild(rBtn);
        }
        row.appendChild(btns);
        claimsBox.appendChild(row);
      });
    }

    const notifBox = document.getElementById("notifications-list");
    if (!notifications.length) {
      renderEmptyState(notifBox, "No notifications", "Match and handover alerts appear here.");
    } else {
      clearNode(notifBox);
      notifications.forEach((n) => {
        const row = el("div", "list-row");
        const head = el("div", "card__header");
        const titleWrap = el("div", "btn-group");
        titleWrap.appendChild(el("strong", "", n.title));
        const catGuess = /match/i.test(n.title)
          ? "Match"
          : /handover|recover/i.test(n.title)
          ? "Handover"
          : /claim|verif/i.test(n.title)
          ? "Claim"
          : "System";
        titleWrap.appendChild(el("span", "badge badge--info", catGuess));
        head.appendChild(titleWrap);
        head.appendChild(
          el(
            "span",
            n.is_read ? "badge badge--neutral" : "badge badge--warning",
            n.is_read ? "Read" : "Unread"
          )
        );
        row.appendChild(head);
        row.appendChild(el("p", "text-sm", n.message));
        if (n.created_at) {
          row.appendChild(el("p", "text-xs text-muted", new Date(n.created_at).toLocaleString()));
        }
        if (!n.is_read) {
          const readBtn = el("button", "btn btn--secondary mt-8", "Mark as read");
          readBtn.type = "button";
          readBtn.addEventListener("click", async () => {
            await apiFetch(`/api/notifications/${n.id}/read`, { method: "POST" });
            await loadDashboard();
          });
          row.appendChild(readBtn);
        }
        notifBox.appendChild(row);
      });
    }

    renderAuditList(document.getElementById("dash-recent-activity"), logs, 5);
    renderAuditList(document.getElementById("activity-list"), logs, null);
    await refreshUnreadCount();
  } catch (err) {
    showError(err.message);
  }
}

/* Admin Dashboard */
function renderAdminChart(container, breakdown) {
  clearNode(container);
  if (!breakdown || !breakdown.length) {
    container.appendChild(el("p", "text-sm text-muted", "No category data yet."));
    return;
  }
  const maxVal = Math.max(...breakdown.map((d) => d.count), 1);
  const height = breakdown.length * 34 + 16;
  const svg = svgEl("svg", {
    class: "chart-svg",
    viewBox: `0 0 560 ${height}`,
    role: "img",
    "aria-label": "Category distribution SVG bar chart",
  });
  breakdown.forEach((row, idx) => {
    const y = 12 + idx * 34;
    const width = Math.max(10, Math.round((row.count / maxVal) * 320));
    const lbl = svgEl("text", { x: 4, y: y + 16, fill: "currentColor", "font-size": 13 });
    lbl.textContent = row.category;
    svg.appendChild(lbl);
    svg.appendChild(
      svgEl("rect", {
        x: 130,
        y: y + 2,
        width,
        height: 18,
        rx: 4,
        fill: "var(--color-primary)",
      })
    );
    const val = svgEl("text", { x: 140 + width, y: y + 16, fill: "currentColor", "font-size": 13 });
    val.textContent = String(row.count);
    svg.appendChild(val);
  });
  container.appendChild(svg);
}

async function loadAdminDashboard() {
  if (!state.user || state.user.role !== "admin") return;
  const statsBox = document.getElementById("admin-stats-cards");
  const chartBox = document.getElementById("admin-chart-container");
  const tbody = document.getElementById("admin-claims-tbody");
  const auditBox = document.getElementById("admin-audit-list");

  const params = new URLSearchParams();
  const ag = document.getElementById("audit-agent").value.trim();
  const act = document.getElementById("audit-action").value.trim();
  if (ag) params.set("agent_name", ag);
  if (act) params.set("action", act);

  try {
    const [stats, claims, logs] = await Promise.all([
      apiFetch("/api/admin/stats"),
      apiFetch("/api/admin/claims"),
      apiFetch(`/api/admin/audit-logs?${params.toString()}`),
    ]);

    clearNode(statsBox);
    [
      ["Lost Reports", stats.lost_count, true],
      ["Found Reports", stats.found_count, true],
      ["Total Matches", stats.matched_count, true],
      ["Recovered", `${stats.recovered_count} (${stats.recovery_rate}%)`, false],
    ].forEach(([lbl, val, numeric]) => {
      const tile = el("div", "stat-card stagger-card");
      const vSpan = el("span", "stat-card__value", numeric ? "0" : val);
      tile.appendChild(vSpan);
      tile.appendChild(el("span", "stat-card__label", lbl));
      statsBox.appendChild(tile);
      if (numeric) animateCounter(vSpan, val);
    });

    renderAdminChart(chartBox, stats.category_breakdown);

    clearNode(tbody);
    claims.forEach((c) => {
      const tr = document.createElement("tr");
      tr.appendChild(el("td", "", `#${c.id} (Match #${c.match_id})`));
      tr.appendChild(el("td", "", c.status));
      tr.appendChild(el("td", "", `${c.attempts}/3`));
      const notesTd = document.createElement("td");
      const notesInput = document.createElement("input");
      notesInput.type = "text";
      notesInput.className = "field__control";
      notesInput.placeholder = "Admin notes";
      notesInput.setAttribute("aria-label", `Review notes for claim ${c.id}`);
      notesTd.appendChild(notesInput);
      tr.appendChild(notesTd);

      const actTd = document.createElement("td");
      const group = el("div", "btn-group");
      const appBtn = el("button", "btn btn--primary", "Approve");
      appBtn.type = "button";
      appBtn.addEventListener("click", async () => {
        await apiFetch(`/api/admin/claims/${c.id}/review`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: "approve", notes: notesInput.value.trim() }),
        });
        showStatus(`Claim #${c.id} approved.`);
        await loadAdminDashboard();
      });
      const rejBtn = el("button", "btn btn--danger", "Reject");
      rejBtn.type = "button";
      rejBtn.addEventListener("click", async () => {
        await apiFetch(`/api/admin/claims/${c.id}/review`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ decision: "reject", notes: notesInput.value.trim() }),
        });
        showStatus(`Claim #${c.id} rejected.`);
        await loadAdminDashboard();
      });
      group.appendChild(appBtn);
      group.appendChild(rejBtn);
      actTd.appendChild(group);
      tr.appendChild(actTd);
      tbody.appendChild(tr);
    });

    renderAuditList(auditBox, logs, null);
  } catch (err) {
    showError(err.message);
  }
}

/* Event Bindings */
function bindEvents() {
  document.getElementById("btn-theme-toggle").addEventListener("click", toggleTheme);
  document.getElementById("btn-theme-mobile").addEventListener("click", toggleTheme);

  const hamBtn = document.getElementById("btn-hamburger");
  hamBtn.addEventListener("click", () => {
    const drawer = document.getElementById("mobile-drawer");
    const open = drawer.classList.toggle("hidden") === false;
    hamBtn.setAttribute("aria-expanded", open ? "true" : "false");
  });

  document.getElementById("brand-home-link").addEventListener("click", (e) => {
    e.preventDefault();
    navigate(state.user ? (state.user.role === "admin" ? "admin" : "dashboard") : "login");
  });

  document.body.addEventListener("click", (e) => {
    const navTarget = e.target.closest(".nav-link");
    if (navTarget && navTarget.dataset.nav) {
      e.preventDefault();
      navigate(navTarget.dataset.nav);
    }
  });

  document.querySelectorAll(".dash-sub-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchDashSubPanel(btn.dataset.dash));
  });

  document.getElementById("btn-view-all-activity").addEventListener("click", () => {
    switchDashSubPanel("activity");
  });

  /* Auth Tabs, Links & Arrow Key Navigation */
  const tabLogin = document.getElementById("tab-login");
  const tabReg = document.getElementById("tab-register");
  function activateAuthTab(which) {
    const isLogin = which === "login";
    tabLogin.setAttribute("aria-selected", isLogin ? "true" : "false");
    tabReg.setAttribute("aria-selected", isLogin ? "false" : "true");
    document.getElementById("panel-login").classList.toggle("hidden", !isLogin);
    document.getElementById("panel-register").classList.toggle("hidden", isLogin);
    setAuthHeading(!isLogin);
    showInlineBanner("login-form-error", "");
    showInlineBanner("register-form-error", "");
    window.history.replaceState({}, "", isLogin ? "/login" : "/register");
  }
  tabLogin.addEventListener("click", () => activateAuthTab("login"));
  tabReg.addEventListener("click", () => activateAuthTab("register"));
  document.getElementById("link-to-register").addEventListener("click", () => activateAuthTab("register"));
  document.getElementById("link-to-login").addEventListener("click", () => activateAuthTab("login"));

  [tabLogin, tabReg].forEach((tab) => {
    tab.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        const next = tab === tabLogin ? "register" : "login";
        activateAuthTab(next);
        (next === "login" ? tabLogin : tabReg).focus();
      }
    });
  });

  /* Show/Hide Password Controls */
  [
    ["toggle-login-pwd", "login-password"],
    ["toggle-reg-pwd", "reg-password"],
    ["toggle-reg-confirm-pwd", "reg-confirm-password"],
  ].forEach(([btnId, inpId]) => {
    const b = document.getElementById(btnId);
    const inp = document.getElementById(inpId);
    if (!b || !inp) return;
    b.addEventListener("click", () => {
      const showing = inp.type === "text";
      inp.type = showing ? "password" : "text";
      b.textContent = showing ? "Show" : "Hide";
      b.setAttribute("aria-pressed", showing ? "false" : "true");
    });
  });

  /* Live Password Strength Indicator */
  document.getElementById("reg-password").addEventListener("input", (e) => {
    const info = evaluatePasswordStrength(e.target.value);
    const fill = document.getElementById("reg-strength-fill");
    const lbl = document.getElementById("reg-strength-label");
    if (fill) {
      if (info.level) {
        fill.setAttribute("data-level", info.level);
      } else {
        fill.removeAttribute("data-level");
      }
    }
    if (lbl) lbl.textContent = info.label;
  });

  function postLoginNavigate(user, serverRedirectTo) {
    const chosen = isSafeInternalPath(state.pendingNext)
      ? state.pendingNext
      : isSafeInternalPath(serverRedirectTo)
      ? serverRedirectTo
      : user.role === "admin"
      ? "/admin"
      : "/dashboard";
    state.pendingNext = null;
    showInlineBanner("auth-redirect-banner", "");
    navigate(pathToNavKey(chosen));
  }

  /* Judge Demo Quick Login */
  document.querySelectorAll(".demo-login-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const uname = btn.dataset.demoUser;
      await withLoading(btn, async () => {
        try {
          await apiFetch("/api/demo/load", { method: "POST" });
          const nextParam = state.pendingNext ? `?next=${encodeURIComponent(state.pendingNext)}` : "";
          const data = await apiFetch(`/api/auth/login${nextParam}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username: uname, password: DEMO_PASSWORDS[uname] }),
          });
          state.user = data.user;
          updateUserUI();
          showStatus(`Signed in as ${data.user.full_name || data.user.username} (${data.user.role}).`);
          postLoginNavigate(data.user, data.redirect_to);
        } catch (err) {
          showInlineBanner("login-form-error", err.message);
          showError(err.message);
        }
      });
    });
  });

  /* Login Form */
  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const btn = document.getElementById("btn-login-submit");
    const identifier = form.username.value.trim();
    const pwd = form.password.value;
    const rememberMe = Boolean(form.remember_me?.checked);

    showInlineBanner("login-form-error", "");
    let valid = true;
    if (!identifier) {
      setFieldError("login-username", "login-username-err", "Enter your campus email or username.");
      valid = false;
    } else {
      setFieldError("login-username", "login-username-err", "");
    }
    if (!pwd) {
      setFieldError("login-password", "login-password-err", "Enter your password.");
      valid = false;
    } else {
      setFieldError("login-password", "login-password-err", "");
    }
    if (!valid) return;

    await withLoading(btn, async () => {
      try {
        const nextParam = state.pendingNext ? `?next=${encodeURIComponent(state.pendingNext)}` : "";
        const data = await apiFetch(`/api/auth/login${nextParam}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username: identifier,
            password: pwd,
            remember_me: rememberMe,
          }),
        });
        state.user = data.user;
        updateUserUI();
        showStatus(`Welcome back, ${data.user.full_name || data.user.username}!`);
        postLoginNavigate(data.user, data.redirect_to);
      } catch (err) {
        showInlineBanner("login-form-error", err.message);
        showError(err.message);
      }
    });
  });

  /* Register Form */
  document.getElementById("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const btn = document.getElementById("btn-register-submit");
    const fullName = form.full_name.value.trim();
    const email = form.email.value.trim();
    const password = form.password.value;
    const confirmPwd = form.confirm_password.value;
    const termsAccepted = Boolean(form.terms_accepted.checked);

    showInlineBanner("register-form-error", "");
    showInlineBanner("register-success-banner", "");

    let valid = true;
    if (fullName.length < 2) {
      setFieldError("reg-fullname", "reg-fullname-err", "Enter your full name (min 2 chars).");
      valid = false;
    } else {
      setFieldError("reg-fullname", "reg-fullname-err", "");
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
      setFieldError("reg-email", "reg-email-err", "Enter a valid college email address.");
      valid = false;
    } else {
      setFieldError("reg-email", "reg-email-err", "");
    }
    if (password.length < 8) {
      setFieldError("reg-password", "reg-password-err", "Password must be at least 8 characters.");
      valid = false;
    } else {
      setFieldError("reg-password", "reg-password-err", "");
    }
    if (confirmPwd !== password) {
      setFieldError("reg-confirm-password", "reg-confirm-err", "Passwords do not match.");
      valid = false;
    } else {
      setFieldError("reg-confirm-password", "reg-confirm-err", "");
    }
    if (!termsAccepted) {
      setFieldError("reg-terms", "reg-terms-err", "Please accept the campus verification rules.");
      valid = false;
    } else {
      setFieldError("reg-terms", "reg-terms-err", "");
    }
    if (!valid) return;

    await withLoading(btn, async () => {
      try {
        const nextParam = state.pendingNext ? `?next=${encodeURIComponent(state.pendingNext)}` : "";
        const data = await apiFetch(`/api/auth/register${nextParam}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email,
            full_name: fullName,
            password,
            terms_accepted: termsAccepted,
          }),
        });
        state.user = data.user;
        updateUserUI();
        showInlineBanner(
          "register-success-banner",
          `Account created for ${data.user.full_name}! Opening your dashboard...`
        );
        showStatus(`Account created for ${data.user.full_name}.`);
        const delayMs = prefersReducedMotion() ? 0 : 320;
        setTimeout(() => {
          showInlineBanner("register-success-banner", "");
          form.reset();
          postLoginNavigate(data.user, data.redirect_to);
        }, delayMs);
      } catch (err) {
        showInlineBanner("register-form-error", err.message);
        showError(err.message);
      }
    });
  });

  async function handleLogout() {
    await apiFetch("/api/auth/logout", { method: "POST" });
    state.user = null;
    state.pendingNext = null;
    updateUserUI();
    showStatus("Signed out safely.");
    navigate("login");
  }
  document.getElementById("btn-logout").addEventListener("click", handleLogout);
  document.getElementById("mobile-logout-btn").addEventListener("click", handleLogout);
  document.getElementById("mobile-bottom-logout").addEventListener("click", handleLogout);

  /* Report Form Stepper & Interactions */
  document.getElementById("report-type").addEventListener("change", (e) => {
    document
      .getElementById("private-details-group")
      .classList.toggle("hidden", e.target.value !== "found");
  });

  document.getElementById("report-location-filter").addEventListener("input", (e) => {
    const q = e.target.value.trim().toLowerCase();
    const filtered = state.locations.filter((loc) => loc.replace(/_/g, " ").includes(q));
    populateSelect("report-location", filtered.length ? filtered : state.locations);
  });

  document.getElementById("report-form").addEventListener("input", debounce(saveDraftInMemory, 250));

  document.getElementById("btn-step1-next").addEventListener("click", () => {
    if (validateStep1()) setReportStep(2);
  });
  document.getElementById("btn-step2-prev").addEventListener("click", () => setReportStep(1));
  document.getElementById("btn-step2-next").addEventListener("click", () => setReportStep(3));
  document.getElementById("btn-step3-prev").addEventListener("click", () => setReportStep(2));
  document.querySelectorAll(".stepper__item").forEach((pill) => {
    pill.addEventListener("click", () => {
      const target = Number(pill.dataset.step);
      if (target === 1 || validateStep1()) setReportStep(target);
    });
  });

  document.getElementById("btn-improve-desc").addEventListener("click", async (e) => {
    if (!state.user) {
      showError("Sign in first to use Improve my description.");
      return;
    }
    const form = document.getElementById("report-form");
    await withLoading(e.currentTarget, async () => {
      try {
        const res = await apiFetch("/api/items/improve-description", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            report_type: form.report_type.value,
            name: form.name.value.trim(),
            category: form.category.value,
            colour: form.colour.value.trim(),
            brand: form.brand.value.trim(),
            description: form.description.value.trim() || "Lost campus item",
          }),
        });
        form.description.value = res.improved_description;
        document.getElementById("improve-desc-hints").textContent = res.missing_hints.length
          ? `(${res.mode}) ${res.missing_hints.join(" ")}`
          : `(${res.mode}) Description polished.`;
      } catch (err) {
        showError(err.message);
      }
    });
  });

  const dropzone = document.getElementById("photo-dropzone");
  const photoInput = document.getElementById("report-photo");
  dropzone.addEventListener("click", () => photoInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      photoInput.click();
    }
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("is-dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("is-dragover");
    if (e.dataTransfer?.files?.length) handlePhotoSelection(e.dataTransfer.files[0]);
  });
  photoInput.addEventListener("change", () => {
    if (photoInput.files.length) handlePhotoSelection(photoInput.files[0]);
  });
  document.getElementById("btn-replace-photo").addEventListener("click", () => photoInput.click());
  document.getElementById("btn-remove-photo").addEventListener("click", () => {
    state.compressedPhotoFile = null;
    photoInput.value = "";
    document.getElementById("photo-preview-wrap").classList.add("hidden");
  });

  document.getElementById("report-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.user) {
      showError("Please sign in before submitting a report.");
      navigate("login");
      return;
    }
    if (!validateStep1()) {
      setReportStep(1);
      return;
    }
    const form = e.target;
    const submitBtn = document.getElementById("btn-submit-report");
    const fd = new FormData(form);
    if (state.compressedPhotoFile) fd.set("photo", state.compressedPhotoFile);
    if (form.event_time.value) fd.set("event_time", new Date(form.event_time.value).toISOString());

    await withLoading(submitBtn, async () => {
      try {
        const created = await apiFetch("/api/items", { method: "POST", body: fd });
        form.reset();
        state.compressedPhotoFile = null;
        document.getElementById("photo-preview-wrap").classList.add("hidden");
        form.classList.add("hidden");
        document.getElementById("report-success-screen").classList.remove("hidden");
        document.getElementById("report-success-msg").textContent =
          `Report #${created.id} (${created.name}) submitted! Agents are scanning for matches.`;
        document.getElementById("report-success-hints").textContent = created.duplicate_warning
          ? created.duplicate_warning
          : (created.context_hints || []).join(" ");
        showStatus(`Report #${created.id} submitted.`);
      } catch (err) {
        showError(err.message);
      }
    });
  });

  document.getElementById("btn-goto-dashboard").addEventListener("click", () => navigate("dashboard"));
  document.getElementById("btn-new-report").addEventListener("click", () => navigate("report-lost"));

  /* Authenticated Directory & Dashboard Filters (Debounced) */
  document.getElementById("browse-filter-form").addEventListener("submit", (e) => {
    e.preventDefault();
    state.publicPage = 1;
    loadPublicItems();
  });
  document.getElementById("filter-search").addEventListener(
    "input",
    debounce(() => {
      state.publicPage = 1;
      loadPublicItems();
    }, 300)
  );
  document.getElementById("btn-prev-page").addEventListener("click", () => {
    if (state.publicPage > 1) {
      state.publicPage -= 1;
      loadPublicItems();
    }
  });
  document.getElementById("btn-next-page").addEventListener("click", () => {
    if (state.publicPage * state.publicPageSize < state.publicTotal) {
      state.publicPage += 1;
      loadPublicItems();
    }
  });

  document.getElementById("dash-filter-form").addEventListener("submit", (e) => {
    e.preventDefault();
    loadDashboard();
  });
  document.getElementById("dash-keyword").addEventListener("input", debounce(loadDashboard, 300));
  document.querySelectorAll(".status-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.dashStatusFilter = tab.dataset.status || "";
      document.querySelectorAll(".status-tab").forEach((t) =>
        t.setAttribute("aria-selected", t === tab ? "true" : "false")
      );
      loadDashboard();
    });
  });

  document.getElementById("btn-refresh-dashboard").addEventListener("click", loadDashboard);
  document.getElementById("btn-save-prefs").addEventListener("click", async () => {
    await apiFetch("/api/notifications/preferences", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        notify_in_app: document.getElementById("pref-in-app").checked,
        notify_email: document.getElementById("pref-email").checked,
      }),
    });
    showStatus("Notification preferences updated.");
  });

  document.getElementById("btn-close-modal").addEventListener("click", closeMatchModal);
  document.getElementById("btn-refresh-admin").addEventListener("click", loadAdminDashboard);
  document.getElementById("admin-audit-filter").addEventListener("submit", (e) => {
    e.preventDefault();
    loadAdminDashboard();
  });
  document.getElementById("btn-run-expiry").addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/run-expiry-check", { method: "POST" });
    showStatus(`Expiry check: ${res.reminders_sent} reminder(s), ${res.found_flagged} flagged.`);
    await loadAdminDashboard();
  });

  async function triggerDemoLoad() {
    const res = await apiFetch("/api/demo/load", { method: "POST" });
    showStatus(res.message || "Demo scenario loaded.");
    if (state.user) await loadDashboard();
  }
  document.getElementById("btn-load-demo").addEventListener("click", triggerDemoLoad);
  document.getElementById("mobile-demo-btn").addEventListener("click", triggerDemoLoad);

  initDetectiveBot({
    getUser: () => state.user,
    onNavigate: navigate,
    onPrefillForm: (prefill, rawMsg) => {
      navigate("report-lost");
      const form = document.getElementById("report-form");
      form.name.value = prefill.name || "";
      form.category.value = prefill.category || "other";
      form.colour.value = prefill.colour || "";
      form.brand.value = prefill.brand || "";
      form.location.value = prefill.location || "library";
      form.description.value = prefill.description || rawMsg;
      if (prefill.event_time) {
        form.event_time.value = prefill.event_time.slice(0, 16);
      }
      saveDraftInMemory();
    },
  });

  const quickBotBtn = document.getElementById("dash-quick-bot");
  if (quickBotBtn) {
    quickBotBtn.addEventListener("click", () => {
      document.getElementById("btn-open-bot").click();
    });
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  initTheme();
  bindEvents();
  try {
    await loadMeta();
  } catch (err) {
    showError(err.message);
  }
  await refreshSession();

  const urlParams = new URLSearchParams(window.location.search);
  const nextRaw = urlParams.get("next");
  const msgRaw = urlParams.get("msg");
  if (isSafeInternalPath(nextRaw)) {
    state.pendingNext = nextRaw;
  }

  const initialNav = pathToNavKey(window.location.pathname);
  if (msgRaw && (initialNav === "login" || initialNav === "register")) {
    showInlineBanner("auth-redirect-banner", msgRaw);
  }
  navigate(initialNav, { skipPush: true, keepBanner: Boolean(msgRaw) });
});
