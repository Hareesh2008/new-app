"use strict";

/**
 * Lost & Found Detective frontend controller.
 * Uses createElement / createElementNS and textContent exclusively for safe DOM updates.
 */

const STATUS_TIMELINE = [
  "REPORTED",
  "MATCHED",
  "CLAIM_PENDING",
  "VERIFIED",
  "HANDOVER",
  "RECOVERED",
];

const state = {
  user: null,
  page: 1,
  pageSize: 12,
  totalPublic: 0,
  locations: [],
  categories: [],
  reportStep: 1,
  compressedPhotoFile: null,
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined && text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, String(v)));
  return node;
}

function clearNode(node) {
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

function showToast(message) {
  const region = document.getElementById("toast-region");
  const toast = el("div", "toast", message);
  region.appendChild(toast);
  setTimeout(() => {
    if (toast.parentNode) {
      toast.parentNode.removeChild(toast);
    }
  }, 4200);
}

function showStatus(message) {
  const box = document.getElementById("live-status");
  const errBox = document.getElementById("live-alert");
  errBox.classList.add("hidden");
  box.textContent = message;
  box.classList.remove("hidden");
  showToast(message);
}

function showError(message) {
  const box = document.getElementById("live-alert");
  const statusBox = document.getElementById("live-status");
  statusBox.classList.add("hidden");
  box.textContent = message;
  box.classList.remove("hidden");
  showToast(message);
}

function showSkeletons(container, count = 3) {
  clearNode(container);
  for (let i = 0; i < count; i += 1) {
    container.appendChild(el("div", "skeleton", ""));
  }
}

function renderEmptyState(container, title, subtitle) {
  clearNode(container);
  const box = el("div", "empty-state");
  box.appendChild(el("strong", "", title));
  box.appendChild(el("p", "muted", subtitle));
  container.appendChild(box);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    credentials: "same-origin",
    ...options,
  });
  let data = null;
  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await res.json();
  }
  if (!res.ok) {
    const detail =
      data && typeof data.detail === "string"
        ? data.detail
        : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data;
}

/* Theme management */
function applyTheme(theme) {
  const root = document.documentElement;
  const btn = document.getElementById("btn-theme-toggle");
  if (theme === "dark") {
    root.setAttribute("data-theme", "dark");
    btn.textContent = "Light theme";
    btn.setAttribute("aria-pressed", "true");
  } else {
    root.setAttribute("data-theme", "light");
    btn.textContent = "Dark theme";
    btn.setAttribute("aria-pressed", "false");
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

/* Navigation & Stepper */
function switchSection(sectionKey) {
  document.querySelectorAll(".panel-section").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `section-${sectionKey}`);
  });
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    const active = btn.dataset.section === sectionKey;
    btn.classList.toggle("active", active);
    if (active) {
      btn.setAttribute("aria-current", "page");
    } else {
      btn.removeAttribute("aria-current");
    }
  });

  if (sectionKey === "browse") {
    loadPublicItems();
  } else if (sectionKey === "dashboard" && state.user) {
    loadDashboard();
  } else if (sectionKey === "activity" && state.user) {
    loadActivity();
  } else if (sectionKey === "admin" && state.user && state.user.role === "admin") {
    loadAdminQueue();
  }
}

function setReportStep(stepNum) {
  state.reportStep = stepNum;
  [1, 2, 3].forEach((n) => {
    document.getElementById(`report-step-${n}`).classList.toggle("hidden", n !== stepNum);
  });
  document.querySelectorAll(".step-pill").forEach((pill) => {
    const active = Number(pill.dataset.step) === stepNum;
    pill.classList.toggle("active", active);
    if (active) {
      pill.setAttribute("aria-current", "step");
    } else {
      pill.removeAttribute("aria-current");
    }
  });
  if (stepNum === 3) {
    renderReportReview();
  }
}

function renderReportReview() {
  const form = document.getElementById("report-form");
  const box = document.getElementById("report-review-summary");
  clearNode(box);
  const rows = [
    ["Type", form.report_type.value.toUpperCase()],
    ["Name", form.name.value],
    ["Category", form.category.value],
    ["Colour", form.colour.value],
    ["Brand", form.brand.value || "N/A"],
    ["Location", form.location.value.replace(/_/g, " ")],
    ["Date & Time", form.event_time.value || "Not set"],
    ["Description", form.description.value],
    ["Photo attached", state.compressedPhotoFile ? state.compressedPhotoFile.name : "None"],
  ];
  rows.forEach(([k, v]) => {
    const p = el("p", "", "");
    p.appendChild(el("strong", "", `${k}: `));
    p.appendChild(document.createTextNode(String(v)));
    box.appendChild(p);
  });
}

/* Client-side drag-and-drop & canvas compression */
function handleSelectedPhoto(file) {
  if (!file) return;
  const allowed = ["image/jpeg", "image/png", "image/webp"];
  if (!allowed.includes(file.type)) {
    showError("Please choose a JPEG, PNG, or WEBP image.");
    return;
  }
  const preview = document.getElementById("photo-preview");
  const info = document.getElementById("photo-meta-info");
  const reader = new FileReader();
  reader.onload = () => {
    const img = new Image();
    img.onload = () => {
      const maxSide = 1024;
      let w = img.width;
      let h = img.height;
      if (w > maxSide || h > maxSide) {
        const scale = maxSide / Math.max(w, h);
        w = Math.round(w * scale);
        h = Math.round(h * scale);
      }
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, w, h);
      canvas.toBlob(
        (blob) => {
          if (!blob) return;
          const compressed = new File([blob], "upload.jpg", { type: "image/jpeg" });
          state.compressedPhotoFile = compressed;
          preview.src = URL.createObjectURL(blob);
          preview.classList.remove("hidden");
          info.textContent = `Ready: ${w}x${h}px (${Math.round(compressed.size / 1024)} KB compressed)`;
        },
        "image/jpeg",
        0.85
      );
    };
    img.src = String(reader.result);
  };
  reader.readAsDataURL(file);
}

/* Score Ring & Timeline Components */
function createScoreRing(score, confidenceLabel) {
  const pct = Math.round(score * 100);
  const labelText =
    pct >= 80 ? "Strong match" : pct >= 60 ? "Possible match" : "Weak match";
  const wrap = el("div", "score-ring-wrap");

  const r = 27;
  const circ = 2 * Math.PI * r;
  const offset = circ * (1 - Math.min(1, Math.max(0, score)));

  const svg = svgEl("svg", {
    class: "score-ring",
    viewBox: "0 0 68 68",
    role: "img",
    "aria-label": `${pct}% ${labelText}`,
  });
  svg.appendChild(svgEl("circle", { class: "score-ring-bg", cx: 34, cy: 34, r }));
  const fg = svgEl("circle", {
    class: "score-ring-fg",
    cx: 34,
    cy: 34,
    r,
    "stroke-dasharray": circ.toFixed(2),
    "stroke-dashoffset": offset.toFixed(2),
  });
  svg.appendChild(fg);
  const textNode = svgEl("text", { class: "score-ring-text", x: 34, y: 34 });
  textNode.textContent = `${pct}%`;
  svg.appendChild(textNode);
  wrap.appendChild(svg);

  const badgeCls =
    confidenceLabel === "High"
      ? "badge badge-high"
      : confidenceLabel === "Medium"
      ? "badge badge-medium"
      : "badge badge-low";
  wrap.appendChild(el("span", badgeCls, `${pct}% · ${labelText}`));
  return wrap;
}

function createStatusTimeline(currentStatus) {
  const ul = el("ul", "timeline");
  ul.setAttribute("aria-label", `Item status timeline, currently ${currentStatus}`);
  const currentIdx = STATUS_TIMELINE.indexOf(currentStatus);
  STATUS_TIMELINE.forEach((step, idx) => {
    const cls =
      idx < currentIdx
        ? "timeline-step done"
        : idx === currentIdx
        ? "timeline-step current"
        : "timeline-step";
    ul.appendChild(el("li", cls, step.replace("_", " ")));
  });
  return ul;
}

/* Metadata, Stats & Auth UI */
function populateDropdown(selectId, values, includeAllLabel) {
  const select = document.getElementById(selectId);
  if (!select) return;
  clearNode(select);
  if (includeAllLabel) {
    const opt = el("option", "", includeAllLabel);
    opt.value = "";
    select.appendChild(opt);
  }
  values.forEach((val) => {
    const opt = el("option", "", val.replace(/_/g, " "));
    opt.value = val;
    select.appendChild(opt);
  });
}

async function loadMetadataAndStats() {
  const [meta, stats] = await Promise.all([
    apiFetch("/api/meta"),
    apiFetch("/api/stats/public"),
  ]);
  state.locations = meta.locations || [];
  state.categories = meta.categories || [];

  const modeBadge = document.getElementById("ai-mode-badge");
  modeBadge.textContent = meta.mode_label || "Local mode";
  modeBadge.className = meta.ai_enhanced ? "badge badge-high" : "badge badge-neutral";

  populateDropdown("filter-category", state.categories, "All");
  populateDropdown("filter-location", state.locations, "All");
  populateDropdown("dash-category", state.categories, "All");
  populateDropdown("dash-location", state.locations, "All");
  populateDropdown("report-category", state.categories, null);
  populateDropdown("report-location", state.locations, null);

  document.getElementById("stat-lost").textContent = stats.lost;
  document.getElementById("stat-found").textContent = stats.found;
  document.getElementById("stat-matched").textContent = stats.matched;
  document.getElementById("stat-recovered").textContent = stats.recovered;
}

function updateUserUI() {
  const statusEl = document.getElementById("user-status-text");
  const logoutBtn = document.getElementById("btn-logout");
  const adminNavBtn = document.getElementById("nav-admin-btn");
  const authNotice = document.getElementById("report-auth-notice");

  if (state.user) {
    statusEl.textContent = `Signed in: ${state.user.username} (${state.user.role})`;
    logoutBtn.classList.remove("hidden");
    authNotice.classList.add("hidden");
    adminNavBtn.classList.toggle("hidden", state.user.role !== "admin");
    refreshUnreadBadge();
  } else {
    statusEl.textContent = "Not signed in";
    logoutBtn.classList.add("hidden");
    adminNavBtn.classList.add("hidden");
    authNotice.classList.remove("hidden");
    document.getElementById("nav-unread-badge").classList.add("hidden");
  }
}

async function refreshUnreadBadge() {
  if (!state.user) return;
  try {
    const res = await apiFetch("/api/notifications/unread-count");
    const badge = document.getElementById("nav-unread-badge");
    badge.textContent = String(res.unread);
    badge.classList.toggle("hidden", res.unread <= 0);
  } catch {
    // ignore non-critical badge error
  }
}

async function refreshCurrentUser() {
  try {
    state.user = await apiFetch("/api/auth/me");
  } catch {
    state.user = null;
  }
  updateUserUI();
}

/* Public Browse */
async function loadPublicItems() {
  const grid = document.getElementById("public-items-grid");
  showSkeletons(grid, 3);

  const params = new URLSearchParams({
    report_type: document.getElementById("filter-type").value,
    page: String(state.page),
    page_size: String(state.pageSize),
  });
  const cat = document.getElementById("filter-category").value;
  const col = document.getElementById("filter-colour").value.trim();
  const loc = document.getElementById("filter-location").value;
  const search = document.getElementById("filter-search").value.trim();
  if (cat) params.set("category", cat);
  if (col) params.set("colour", col);
  if (loc) params.set("location", loc);
  if (search) params.set("search", search);

  try {
    const data = await apiFetch(`/api/items/public?${params.toString()}`);
    state.totalPublic = data.total;
    document.getElementById("pagination-info").textContent =
      `Page ${data.page} (${data.total} total)`;
    document.getElementById("btn-prev-page").disabled = data.page <= 1;
    document.getElementById("btn-next-page").disabled =
      data.page * data.page_size >= data.total;

    if (!data.items.length) {
      renderEmptyState(grid, "No campus items found", "Try clearing filters or click Load Demo Scenario.");
      return;
    }

    clearNode(grid);
    data.items.forEach((item) => {
      const card = el("article", "card");
      if (item.has_image && state.user) {
        const img = document.createElement("img");
        img.className = "item-thumb";
        img.src = `/api/items/${item.id}/image`;
        img.alt = `Photo of ${item.name} (${item.colour} ${item.category})`;
        card.appendChild(img);
      }
      card.appendChild(el("h3", "", item.name));
      card.appendChild(
        el("span", "badge badge-neutral", `${item.report_type.toUpperCase()} · ${item.status}`)
      );
      card.appendChild(
        el(
          "p",
          "",
          `Category: ${item.category} | Colour: ${item.colour}${item.brand ? ` | Brand: ${item.brand}` : ""}`
        )
      );
      card.appendChild(el("p", "", `Location: ${item.location.replace(/_/g, " ")}`));
      card.appendChild(el("p", "muted", item.description));
      if (item.has_image && !state.user) {
        card.appendChild(el("p", "hint", "Sign in to view uploaded photo and check matches."));
      }
      grid.appendChild(card);
    });
  } catch (err) {
    showError(err.message);
  }
}

/* Match Detail Modal */
async function openMatchModal(matchId) {
  const backdrop = document.getElementById("match-modal-backdrop");
  const body = document.getElementById("match-modal-body");
  clearNode(body);
  backdrop.classList.remove("hidden");

  try {
    const m = await apiFetch(`/api/matches/${matchId}`);
    body.appendChild(createScoreRing(m.total_score, m.confidence_label));
    body.appendChild(el("p", "mt-md", m.why_matched || ""));
    body.appendChild(
      el("p", "hint", `Suggested campus pickup desk: ${m.suggested_pickup_point || "Campus Desk"}`)
    );

    const photosRow = el("div", "two-col mt-md");
    [
      ["Lost Report", m.lost_item],
      ["Found Report", m.found_item],
    ].forEach(([heading, item]) => {
      const col = el("div", "card");
      col.appendChild(el("h3", "", heading));
      if (item) {
        if (item.has_image) {
          const img = document.createElement("img");
          img.className = "item-thumb";
          img.src = `/api/items/${item.id}/image`;
          img.alt = `Photo of ${item.name}`;
          col.appendChild(img);
        }
        col.appendChild(el("strong", "", item.name));
        col.appendChild(el("p", "muted", `${item.colour} ${item.category} · ${item.location.replace(/_/g, " ")}`));
        col.appendChild(el("p", "", item.description || ""));
      }
      photosRow.appendChild(col);
    });
    body.appendChild(photosRow);

    const barsBox = el("div", "mt-md");
    barsBox.appendChild(el("h3", "", "Factor Breakdown"));
    (m.reasons || []).forEach((r) => {
      const pct = Math.round(r.score * 100);
      const row = el("div", "factor-bar-row");
      const head = el("div", "factor-bar-head");
      head.appendChild(el("span", "", `${r.factor.toUpperCase()} (weight ${r.weight})`));
      head.appendChild(el("span", "", `${pct}%`));
      row.appendChild(head);
      const track = el("div", "factor-track");
      const fill = el("div", "factor-fill");
      fill.style.width = `${pct}%`;
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el("p", "hint", r.reason));
      barsBox.appendChild(row);
    });
    body.appendChild(barsBox);

    const actions = el("div", "btn-row mt-md");
    const claimBtn = el("button", "btn btn-primary", "This is mine — Start Verification");
    claimBtn.type = "button";
    claimBtn.addEventListener("click", async () => {
      backdrop.classList.add("hidden");
      await openClaimVerification(m.id);
    });
    actions.appendChild(claimBtn);

    if (m.claim_id) {
      const abuseBtn = el("button", "btn btn-secondary", "Report Abuse");
      abuseBtn.type = "button";
      abuseBtn.addEventListener("click", async () => {
        await apiFetch(`/api/claims/${m.claim_id}/report-abuse`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reason: "Suspicious or fraudulent claim activity reported from UI." }),
        });
        showStatus("Abuse report submitted to administrators.");
      });
      actions.appendChild(abuseBtn);
    }
    body.appendChild(actions);
    document.getElementById("btn-close-modal").focus();
  } catch (err) {
    showError(err.message);
  }
}

/* Claim Verification & Handover */
async function openClaimVerification(matchId) {
  const workspace = document.getElementById("claim-workspace");
  const body = document.getElementById("claim-workspace-body");
  clearNode(body);
  workspace.classList.remove("hidden");

  try {
    const claim = await apiFetch(`/api/claims/match/${matchId}`, { method: "POST" });
    body.appendChild(
      el(
        "p",
        "",
        `Claim #${claim.claim_id} — Status: ${claim.status} (Attempts: ${claim.attempts}/${claim.max_attempts})`
      )
    );

    if (claim.is_locked) {
      body.appendChild(
        el(
          "p",
          "banner banner-warn",
          "Claim locked after 3 failed attempts and escalated to administrators."
        )
      );
      return;
    }

    const form = document.createElement("form");
    claim.questions.forEach((q) => {
      const group = el("div", "field");
      const inputId = `claim-ans-${q.id}`;
      const label = el("label", "", q.prompt);
      label.setAttribute("for", inputId);
      const input = document.createElement("input");
      input.id = inputId;
      input.name = q.id;
      input.type = "text";
      input.required = true;
      group.appendChild(label);
      group.appendChild(input);
      form.appendChild(group);
    });

    const submitBtn = el("button", "btn btn-primary", "Submit Verification Answers");
    submitBtn.type = "submit";
    form.appendChild(submitBtn);

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const answers = {};
      claim.questions.forEach((q) => {
        answers[q.id] = form.elements[q.id].value.trim();
      });
      try {
        const res = await apiFetch(`/api/claims/${claim.claim_id}/verify`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ answers }),
        });
        showStatus(`Verification: ${res.outcome} — ${res.reason}`);
        await loadDashboard();
      } catch (err) {
        showError(err.message);
      }
    });

    body.appendChild(form);
    workspace.scrollIntoView({ behavior: "smooth" });
  } catch (err) {
    showError(err.message);
  }
}

async function loadDashboard() {
  if (!state.user) {
    showError("Please sign in to view your dashboard.");
    return;
  }
  const matchesBox = document.getElementById("matches-list");
  showSkeletons(matchesBox, 2);

  const params = new URLSearchParams({
    sort_by: document.getElementById("dash-sort").value || "score",
  });
  const kw = document.getElementById("dash-keyword").value.trim();
  const cat = document.getElementById("dash-category").value;
  const col = document.getElementById("dash-colour").value.trim();
  const loc = document.getElementById("dash-location").value;
  const st = document.getElementById("dash-status").value;
  if (kw) params.set("keyword", kw);
  if (cat) params.set("category", cat);
  if (col) params.set("colour", col);
  if (loc) params.set("location", loc);
  if (st) params.set("status", st);

  try {
    const [myItems, matches, claims, notifications, prefs, reminders] = await Promise.all([
      apiFetch("/api/items/mine"),
      apiFetch(`/api/matches?${params.toString()}`),
      apiFetch("/api/claims/mine"),
      apiFetch("/api/notifications"),
      apiFetch("/api/notifications/preferences"),
      apiFetch("/api/items/reminders"),
    ]);

    document.getElementById("pref-in-app").checked = prefs.notify_in_app;
    document.getElementById("pref-email").checked = prefs.notify_email;

    const remBox = document.getElementById("reminders-banner");
    clearNode(remBox);
    if (reminders.length) {
      remBox.classList.remove("hidden");
      remBox.appendChild(el("strong", "", `Still looking for '${reminders[0].name}'? `));
      const confirmBtn = el("button", "btn btn-secondary", "Yes, keep active");
      confirmBtn.type = "button";
      confirmBtn.addEventListener("click", async () => {
        await apiFetch(`/api/items/${reminders[0].id}/confirm-active`, { method: "POST" });
        showStatus("Confirmed report is still active.");
        await loadDashboard();
      });
      remBox.appendChild(confirmBtn);
    } else {
      remBox.classList.add("hidden");
    }

    const itemsBox = document.getElementById("my-items-list");
    if (!myItems.length) {
      renderEmptyState(itemsBox, "No reports yet", "Use Report Lost / Found to create your first report.");
    } else {
      clearNode(itemsBox);
      myItems.forEach((it) => {
        const row = el("div", "list-row");
        row.appendChild(el("strong", "", `${it.name} (${it.report_type.toUpperCase()}) `));
        row.appendChild(el("span", "badge badge-neutral", it.status));
        row.appendChild(el("p", "muted", `${it.category} · ${it.colour} · ${it.location.replace(/_/g, " ")}`));
        row.appendChild(createStatusTimeline(it.status));
        itemsBox.appendChild(row);
      });
    }

    if (!matches.length) {
      renderEmptyState(matchesBox, "No matches found", "Try broadening dashboard filters or load the demo scenario.");
    } else {
      clearNode(matchesBox);
      matches.forEach((m) => {
        const row = el("div", "list-row");
        const head = el("div", "match-card-head");
        head.appendChild(createScoreRing(m.total_score, m.confidence_label));
        const info = el("div", "");
        info.appendChild(
          el(
            "strong",
            "",
            `Lost "${m.lost_item ? m.lost_item.name : m.lost_item_id}" ↔ Found "${m.found_item ? m.found_item.name : m.found_item_id}"`
          )
        );
        info.appendChild(el("p", "muted", m.why_matched || ""));
        head.appendChild(info);
        row.appendChild(head);

        const btns = el("div", "btn-row");
        const detailBtn = el("button", "btn btn-secondary", "View Match Details");
        detailBtn.type = "button";
        detailBtn.addEventListener("click", () => openMatchModal(m.id));
        btns.appendChild(detailBtn);

        const canClaim = !m.claim_status || m.claim_status === "REJECTED" || m.claim_status === "PENDING";
        if (canClaim) {
          const claimBtn = el("button", "btn btn-primary", "This is mine");
          claimBtn.type = "button";
          claimBtn.addEventListener("click", () => openClaimVerification(m.id));
          btns.appendChild(claimBtn);
        } else {
          btns.appendChild(el("span", "badge badge-neutral", `Claim: ${m.claim_status}`));
        }
        row.appendChild(btns);
        matchesBox.appendChild(row);
      });
    }

    const claimsBox = document.getElementById("my-claims-list");
    if (!claims.length) {
      renderEmptyState(claimsBox, "No active claims", "Start a claim from a suggested match.");
    } else {
      clearNode(claimsBox);
      claims.forEach((c) => {
        const row = el("div", "list-row");
        row.appendChild(el("strong", "", `Claim #${c.id} (Match #${c.match_id}) `));
        row.appendChild(el("span", "badge badge-neutral", c.status));
        row.appendChild(el("p", "muted", `Attempts: ${c.attempts}/3 · Locked: ${c.is_locked ? "Yes" : "No"}`));

        if (c.handover_code) {
          row.appendChild(
            el(
              "p",
              "banner banner-info",
              `Handover Desk: ${c.pickup_point} (${c.handover_slot}) · One-time Code: ${c.handover_code}`
            )
          );
        }

        const btns = el("div", "btn-row");
        if (c.status === "VERIFIED") {
          const slotInput = document.createElement("input");
          slotInput.type = "text";
          slotInput.value = "Tomorrow 14:00-15:00";
          slotInput.setAttribute("aria-label", `Handover time slot for claim ${c.id}`);
          const hBtn = el("button", "btn btn-secondary", "Schedule Handover");
          hBtn.type = "button";
          hBtn.addEventListener("click", async () => {
            await apiFetch(`/api/claims/${c.id}/handover`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ handover_slot: slotInput.value.trim() }),
            });
            showStatus("Handover scheduled and one-time code issued.");
            await loadDashboard();
          });
          btns.appendChild(slotInput);
          btns.appendChild(hBtn);
        }
        if (c.status === "VERIFIED" || c.status === "HANDOVER") {
          const codeInput = document.createElement("input");
          codeInput.type = "text";
          codeInput.placeholder = "Enter handover code";
          codeInput.setAttribute("aria-label", `Handover code for claim ${c.id}`);
          const rBtn = el("button", "btn btn-primary", "Confirm Recovery");
          rBtn.type = "button";
          rBtn.addEventListener("click", async () => {
            try {
              await apiFetch(`/api/claims/${c.id}/recover`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ handover_code: codeInput.value.trim() }),
              });
              showStatus(`Claim #${c.id} marked RECOVERED!`);
              await loadDashboard();
              await loadMetadataAndStats();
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
      renderEmptyState(notifBox, "All caught up", "New match and handover alerts appear here.");
    } else {
      clearNode(notifBox);
      notifications.forEach((n) => {
        const row = el("div", "list-row");
        row.appendChild(el("strong", "", `${n.title} `));
        row.appendChild(el("span", "badge badge-neutral", n.is_read ? "Read" : "Unread"));
        row.appendChild(el("p", "", n.message));
        if (!n.is_read) {
          const readBtn = el("button", "btn btn-secondary", "Mark as read");
          readBtn.type = "button";
          readBtn.addEventListener("click", async () => {
            await apiFetch(`/api/notifications/${n.id}/read`, { method: "POST" });
            await loadDashboard();
            await refreshUnreadBadge();
          });
          row.appendChild(readBtn);
        }
        notifBox.appendChild(row);
      });
    }
    await refreshUnreadBadge();
  } catch (err) {
    showError(err.message);
  }
}

/* Activity & Admin */
async function loadActivity() {
  const box = document.getElementById("activity-list");
  if (!state.user) {
    renderEmptyState(box, "Sign in required", "Sign in to view multi-agent collaboration logs.");
    return;
  }
  showSkeletons(box, 2);
  try {
    const logs = await apiFetch("/api/audit-logs");
    if (!logs.length) {
      renderEmptyState(box, "No activity yet", "Submit a report or load the demo scenario.");
      return;
    }
    clearNode(box);
    logs.forEach((entry) => {
      const row = el("div", "list-row");
      row.appendChild(el("span", "badge badge-neutral", entry.agent_name));
      row.appendChild(el("strong", "", ` ${entry.action} `));
      row.appendChild(el("p", "", entry.details));
      box.appendChild(row);
    });
  } catch (err) {
    showError(err.message);
  }
}

function renderAdminSvgChart(container, breakdown) {
  clearNode(container);
  if (!breakdown || !breakdown.length) {
    container.appendChild(el("p", "muted", "No category data yet."));
    return;
  }
  const maxVal = Math.max(...breakdown.map((d) => d.count), 1);
  const height = breakdown.length * 34 + 20;
  const svg = svgEl("svg", {
    class: "chart-svg",
    viewBox: `0 0 520 ${height}`,
    role: "img",
    "aria-label": "Items reported per category bar chart",
  });

  breakdown.forEach((row, idx) => {
    const y = 14 + idx * 34;
    const barW = Math.max(8, Math.round((row.count / maxVal) * 300));
    const lbl = svgEl("text", { x: 4, y: y + 16, fill: "currentColor", "font-size": 13 });
    lbl.textContent = row.category;
    svg.appendChild(lbl);

    svg.appendChild(
      svgEl("rect", {
        x: 130,
        y: y + 2,
        width: barW,
        height: 18,
        rx: 4,
        fill: "var(--primary)",
      })
    );

    const val = svgEl("text", { x: 140 + barW, y: y + 16, fill: "currentColor", "font-size": 13 });
    val.textContent = String(row.count);
    svg.appendChild(val);
  });
  container.appendChild(svg);
}

async function loadAdminQueue() {
  const statsBox = document.getElementById("admin-stats-cards");
  const chartBox = document.getElementById("admin-chart-container");
  const claimsBox = document.getElementById("admin-claims-list");
  const auditBox = document.getElementById("admin-audit-list");

  const agentF = document.getElementById("audit-agent").value.trim();
  const actionF = document.getElementById("audit-action").value.trim();
  const auditParams = new URLSearchParams();
  if (agentF) auditParams.set("agent_name", agentF);
  if (actionF) auditParams.set("action", actionF);

  try {
    const [stats, claims, logs] = await Promise.all([
      apiFetch("/api/admin/stats"),
      apiFetch("/api/admin/claims"),
      apiFetch(`/api/admin/audit-logs?${auditParams.toString()}`),
    ]);

    clearNode(statsBox);
    [
      ["Lost", stats.lost_count],
      ["Found", stats.found_count],
      ["Matched", stats.matched_count],
      ["Recovered", `${stats.recovered_count} (${stats.recovery_rate}%)`],
    ].forEach(([lbl, val]) => {
      const tile = el("div", "stat-tile");
      tile.appendChild(el("span", "stat-val", val));
      tile.appendChild(el("span", "stat-lbl", lbl));
      statsBox.appendChild(tile);
    });

    renderAdminSvgChart(chartBox, stats.category_breakdown);

    if (!claims.length) {
      renderEmptyState(claimsBox, "Queue clear", "No claims awaiting review.");
    } else {
      clearNode(claimsBox);
      claims.forEach((c) => {
        const card = el("article", "card");
        card.appendChild(el("h3", "", `Claim #${c.id} (Match #${c.match_id})`));
        card.appendChild(el("span", "badge badge-neutral", c.status));
        card.appendChild(
          el("p", "muted", `Attempts: ${c.attempts}/3 | Last similarity: ${c.last_similarity_score ?? "N/A"}`)
        );
        const notesInput = document.createElement("input");
        notesInput.type = "text";
        notesInput.placeholder = "Review notes";
        notesInput.setAttribute("aria-label", `Admin review notes for claim ${c.id}`);
        card.appendChild(notesInput);

        const row = el("div", "btn-row");
        const approveBtn = el("button", "btn btn-primary", "Approve");
        approveBtn.type = "button";
        approveBtn.addEventListener("click", async () => {
          await apiFetch(`/api/admin/claims/${c.id}/review`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ decision: "approve", notes: notesInput.value.trim() }),
          });
          showStatus(`Claim #${c.id} approved.`);
          await loadAdminQueue();
        });
        const rejectBtn = el("button", "btn btn-secondary", "Reject");
        rejectBtn.type = "button";
        rejectBtn.addEventListener("click", async () => {
          await apiFetch(`/api/admin/claims/${c.id}/review`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ decision: "reject", notes: notesInput.value.trim() }),
          });
          showStatus(`Claim #${c.id} rejected.`);
          await loadAdminQueue();
        });
        row.appendChild(approveBtn);
        row.appendChild(rejectBtn);
        card.appendChild(row);
        claimsBox.appendChild(card);
      });
    }

    clearNode(auditBox);
    logs.forEach((entry) => {
      const row = el("div", "list-row");
      row.appendChild(el("span", "badge badge-neutral", entry.agent_name));
      row.appendChild(el("strong", "", ` ${entry.action} `));
      row.appendChild(el("p", "", entry.details));
      auditBox.appendChild(row);
    });
  } catch (err) {
    showError(err.message);
  }
}

/* Detective Bot Drawer */
function toggleBotDrawer(open) {
  const drawer = document.getElementById("bot-drawer");
  drawer.classList.toggle("hidden", !open);
  if (open) {
    document.getElementById("bot-input").focus();
  }
}

/* Bind all events */
function bindEvents() {
  document.getElementById("btn-theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    localStorage.setItem("lfd_theme", next);
    applyTheme(next);
  });

  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchSection(btn.dataset.section));
  });

  document.getElementById("hero-report-lost").addEventListener("click", () => {
    document.getElementById("report-type").value = "lost";
    document.getElementById("private-details-group").classList.add("hidden");
    setReportStep(1);
    switchSection("report");
  });

  document.getElementById("hero-report-found").addEventListener("click", () => {
    document.getElementById("report-type").value = "found";
    document.getElementById("private-details-group").classList.remove("hidden");
    setReportStep(1);
    switchSection("report");
  });

  document.getElementById("hero-open-bot").addEventListener("click", () => toggleBotDrawer(true));
  document.getElementById("btn-open-bot").addEventListener("click", () => toggleBotDrawer(true));
  document.getElementById("btn-close-bot").addEventListener("click", () => toggleBotDrawer(false));

  document.getElementById("btn-close-modal").addEventListener("click", () => {
    document.getElementById("match-modal-backdrop").classList.add("hidden");
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      toggleBotDrawer(false);
      document.getElementById("match-modal-backdrop").classList.add("hidden");
    }
  });

  /* Stepper navigation */
  document.querySelectorAll(".step-pill").forEach((pill) => {
    pill.addEventListener("click", () => setReportStep(Number(pill.dataset.step)));
  });
  document.getElementById("btn-step1-next").addEventListener("click", () => setReportStep(2));
  document.getElementById("btn-step2-prev").addEventListener("click", () => setReportStep(1));
  document.getElementById("btn-step2-next").addEventListener("click", () => setReportStep(3));
  document.getElementById("btn-step3-prev").addEventListener("click", () => setReportStep(2));

  /* Drag-and-drop photo upload */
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
    dropzone.classList.add("drag-over");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("drag-over");
    if (e.dataTransfer && e.dataTransfer.files.length) {
      handleSelectedPhoto(e.dataTransfer.files[0]);
    }
  });
  photoInput.addEventListener("change", () => {
    if (photoInput.files.length) {
      handleSelectedPhoto(photoInput.files[0]);
    }
  });

  /* Improve description assistant */
  document.getElementById("btn-improve-desc").addEventListener("click", async () => {
    if (!state.user) {
      showError("Sign in first to use Improve my description.");
      return;
    }
    const form = document.getElementById("report-form");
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
        ? `Suggestions (${res.mode}): ${res.missing_hints.join(" ")}`
        : `Description polished (${res.mode}).`;
    } catch (err) {
      showError(err.message);
    }
  });

  /* Detective Bot chat */
  document.getElementById("bot-chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.user) {
      showError("Please sign in to chat with Detective Bot.");
      switchSection("auth");
      toggleBotDrawer(false);
      return;
    }
    const input = document.getElementById("bot-input");
    const msg = input.value.trim();
    const log = document.getElementById("bot-chat-log");
    log.appendChild(el("div", "chat-msg", `You: ${msg}`));

    try {
      const res = await apiFetch("/api/chat/detective", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: msg }),
      });
      log.appendChild(el("div", "chat-msg", `Detective (${res.mode_label}): ${res.reply}`));
      if (res.prefill) {
        const form = document.getElementById("report-form");
        form.report_type.value = "lost";
        form.name.value = res.prefill.name || "";
        form.category.value = res.prefill.category || "other";
        form.colour.value = res.prefill.colour || "";
        form.brand.value = res.prefill.brand || "";
        form.location.value = res.prefill.location || "library";
        form.description.value = res.prefill.description || msg;
        if (res.prefill.event_time) {
          form.event_time.value = res.prefill.event_time.slice(0, 16);
        }
        document.getElementById("private-details-group").classList.add("hidden");
        setReportStep(1);
        switchSection("report");
      }
      if (res.candidate_matches && res.candidate_matches.length) {
        res.candidate_matches.forEach((cm) => {
          log.appendChild(
            el(
              "div",
              "chat-msg",
              `Found match: ${cm.name} at ${cm.location.replace(/_/g, " ")} (${Math.round(cm.score * 100)}%)`
            )
          );
        });
      }
      input.value = "";
    } catch (err) {
      showError(err.message);
    }
  });

  document.getElementById("browse-filter-form").addEventListener("submit", (e) => {
    e.preventDefault();
    state.page = 1;
    loadPublicItems();
  });

  document.getElementById("dash-filter-form").addEventListener("submit", (e) => {
    e.preventDefault();
    loadDashboard();
  });

  document.getElementById("btn-prev-page").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      loadPublicItems();
    }
  });

  document.getElementById("btn-next-page").addEventListener("click", () => {
    if (state.page * state.pageSize < state.totalPublic) {
      state.page += 1;
      loadPublicItems();
    }
  });

  document.getElementById("report-type").addEventListener("change", (e) => {
    const isFound = e.target.value === "found";
    document.getElementById("private-details-group").classList.toggle("hidden", !isFound);
  });

  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: form.username.value.trim(),
          password: form.password.value,
        }),
      });
      state.user = data.user;
      updateUserUI();
      showStatus(`Welcome back, ${data.user.username}!`);
      switchSection("dashboard");
    } catch (err) {
      showError(err.message);
    }
  });

  document.getElementById("register-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    try {
      const data = await apiFetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: form.username.value.trim(),
          email: form.email.value.trim(),
          full_name: form.full_name.value.trim(),
          password: form.password.value,
        }),
      });
      state.user = data.user;
      updateUserUI();
      showStatus(`Account created for ${data.user.username}.`);
      switchSection("dashboard");
    } catch (err) {
      showError(err.message);
    }
  });

  document.getElementById("btn-logout").addEventListener("click", async () => {
    await apiFetch("/api/auth/logout", { method: "POST" });
    state.user = null;
    updateUserUI();
    showStatus("Signed out.");
    switchSection("browse");
  });

  document.getElementById("report-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.user) {
      showError("Please sign in before submitting a report.");
      switchSection("auth");
      return;
    }
    const form = e.target;
    const formData = new FormData(form);
    if (state.compressedPhotoFile) {
      formData.set("photo", state.compressedPhotoFile);
    }
    const timeVal = form.event_time.value;
    if (timeVal) {
      formData.set("event_time", new Date(timeVal).toISOString());
    }
    try {
      const created = await apiFetch("/api/items", {
        method: "POST",
        body: formData,
      });
      form.reset();
      state.compressedPhotoFile = null;
      document.getElementById("photo-preview").classList.add("hidden");
      document.getElementById("private-details-group").classList.add("hidden");
      setReportStep(1);
      let msg = `Report #${created.id} (${created.name}) submitted!`;
      if (created.duplicate_warning) {
        msg = `${msg} Note: ${created.duplicate_warning}`;
      }
      showStatus(msg);
      await loadMetadataAndStats();
      switchSection("dashboard");
    } catch (err) {
      showError(err.message);
    }
  });

  document.getElementById("btn-save-prefs").addEventListener("click", async () => {
    try {
      await apiFetch("/api/notifications/preferences", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          notify_in_app: document.getElementById("pref-in-app").checked,
          notify_email: document.getElementById("pref-email").checked,
        }),
      });
      showStatus("Notification preferences saved.");
    } catch (err) {
      showError(err.message);
    }
  });

  document.getElementById("btn-refresh-dashboard").addEventListener("click", loadDashboard);
  document.getElementById("btn-refresh-activity").addEventListener("click", loadActivity);
  document.getElementById("btn-refresh-admin").addEventListener("click", loadAdminQueue);
  document.getElementById("admin-audit-filter").addEventListener("submit", (e) => {
    e.preventDefault();
    loadAdminQueue();
  });
  document.getElementById("btn-run-expiry").addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/run-expiry-check", { method: "POST" });
    showStatus(`Expiry check complete: ${res.reminders_sent} reminder(s), ${res.found_flagged} flagged.`);
    await loadAdminQueue();
  });

  document.getElementById("btn-load-demo").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/demo/load", { method: "POST" });
      showStatus(res.message || "Demo scenario loaded! Sign in as student_a or student_b.");
      await loadMetadataAndStats();
      await loadPublicItems();
    } catch (err) {
      showError(err.message);
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  initTheme();
  bindEvents();
  try {
    await loadMetadataAndStats();
  } catch (err) {
    showError(err.message);
  }
  await refreshCurrentUser();
  await loadPublicItems();
});
