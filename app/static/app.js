"use strict";

/**
 * Lost & Found Detective frontend controller.
 * All DOM updates use createElement + textContent (no raw HTML string injection).
 */

const state = {
  user: null,
  page: 1,
  pageSize: 12,
  totalPublic: 0,
  locations: [],
  categories: [],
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

function clearNode(node) {
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

function showStatus(message) {
  const box = document.getElementById("live-status");
  const errBox = document.getElementById("live-alert");
  errBox.classList.add("hidden");
  box.textContent = message;
  box.classList.remove("hidden");
}

function showError(message) {
  const box = document.getElementById("live-alert");
  const statusBox = document.getElementById("live-status");
  statusBox.classList.add("hidden");
  box.textContent = message;
  box.classList.remove("hidden");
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

function switchSection(sectionKey) {
  const sections = document.querySelectorAll(".panel-section");
  sections.forEach((sec) => {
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

function updateUserUI() {
  const statusEl = document.getElementById("user-status-text");
  const logoutBtn = document.getElementById("btn-logout");
  const adminNavBtn = document.getElementById("nav-admin-btn");
  const authNotice = document.getElementById("report-auth-notice");

  if (state.user) {
    statusEl.textContent = `Signed in as ${state.user.username} (${state.user.role})`;
    logoutBtn.classList.remove("hidden");
    authNotice.classList.add("hidden");
    adminNavBtn.classList.toggle("hidden", state.user.role !== "admin");
  } else {
    statusEl.textContent = "Not signed in";
    logoutBtn.classList.add("hidden");
    adminNavBtn.classList.add("hidden");
    authNotice.classList.remove("hidden");
  }
}

function populateDropdown(selectId, values, includeAllLabel) {
  const select = document.getElementById(selectId);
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

async function loadMetadata() {
  const meta = await apiFetch("/api/meta");
  state.locations = meta.locations || [];
  state.categories = meta.categories || [];
  const modeBadge = document.getElementById("ai-mode-badge");
  if (modeBadge) {
    modeBadge.textContent = meta.mode_label || "Local mode";
    modeBadge.className = meta.ai_enhanced ? "badge badge-high" : "badge badge-neutral";
  }
  populateDropdown("filter-category", state.categories, "All categories");
  populateDropdown("filter-location", state.locations, "All locations");
  populateDropdown("report-category", state.categories, null);
  populateDropdown("report-location", state.locations, null);
}

async function refreshCurrentUser() {
  try {
    state.user = await apiFetch("/api/auth/me");
  } catch {
    state.user = null;
  }
  updateUserUI();
}

function confidenceBadgeClass(label) {
  if (label === "High") {
    return "badge badge-high";
  }
  if (label === "Medium") {
    return "badge badge-medium";
  }
  return "badge badge-low";
}

async function loadPublicItems() {
  const grid = document.getElementById("public-items-grid");
  clearNode(grid);

  const reportType = document.getElementById("filter-type").value;
  const category = document.getElementById("filter-category").value;
  const location = document.getElementById("filter-location").value;
  const search = document.getElementById("filter-search").value.trim();

  const params = new URLSearchParams({
    report_type: reportType,
    page: String(state.page),
    page_size: String(state.pageSize),
  });
  if (category) params.set("category", category);
  if (location) params.set("location", location);
  if (search) params.set("search", search);

  try {
    const data = await apiFetch(`/api/items/public?${params.toString()}`);
    state.totalPublic = data.total;
    document.getElementById("pagination-info").textContent =
      `Page ${data.page} (${data.total} total item(s))`;
    document.getElementById("btn-prev-page").disabled = data.page <= 1;
    document.getElementById("btn-next-page").disabled =
      data.page * data.page_size >= data.total;

    if (!data.items.length) {
      grid.appendChild(el("p", "muted", "No matching campus items found for these filters."));
      return;
    }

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
        el("p", "", `Category: ${item.category} | Colour: ${item.colour}${item.brand ? ` | Brand: ${item.brand}` : ""}`)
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
        `Claim #${claim.claim_id} — Status: ${claim.status} (Attempts used: ${claim.attempts}/${claim.max_attempts})`
      )
    );

    if (claim.is_locked) {
      body.appendChild(
        el(
          "p",
          "banner banner-warn",
          "This claim is locked after 3 failed attempts and has been escalated for admin review."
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
        showStatus(`Verification result: ${res.outcome} — ${res.reason}`);
        await loadDashboard();
      } catch (err) {
        showError(err.message);
      }
    });

    body.appendChild(form);
  } catch (err) {
    showError(err.message);
  }
}

async function advanceClaim(claimId, action) {
  try {
    const res = await apiFetch(`/api/claims/${claimId}/${action}`, { method: "POST" });
    showStatus(`Claim #${res.id} updated to ${res.status}.`);
    await loadDashboard();
  } catch (err) {
    showError(err.message);
  }
}

async function loadDashboard() {
  if (!state.user) {
    showError("Please sign in to view your dashboard.");
    return;
  }

  try {
    const [myItems, matches, claims, notifications] = await Promise.all([
      apiFetch("/api/items/mine"),
      apiFetch("/api/matches"),
      apiFetch("/api/claims/mine"),
      apiFetch("/api/notifications"),
    ]);

    const itemsBox = document.getElementById("my-items-list");
    clearNode(itemsBox);
    if (!myItems.length) {
      itemsBox.appendChild(el("p", "muted", "You have not submitted any reports yet."));
    } else {
      myItems.forEach((it) => {
        const row = el("div", "list-row");
        row.appendChild(el("strong", "", `${it.name} (${it.report_type.toUpperCase()}) `));
        row.appendChild(el("span", "badge badge-neutral", it.status));
        row.appendChild(
          el("p", "muted", `${it.category} · ${it.colour} · ${it.location.replace(/_/g, " ")}`)
        );
        itemsBox.appendChild(row);
      });
    }

    const matchesBox = document.getElementById("matches-list");
    clearNode(matchesBox);
    if (!matches.length) {
      matchesBox.appendChild(el("p", "muted", "No candidate matches above threshold yet."));
    } else {
      matches.forEach((m) => {
        const row = el("div", "list-row");
        const pct = Math.round(m.total_score * 100);
        const heading = el("div", "");
        heading.appendChild(
          el(
            "strong",
            "",
            `Lost "${m.lost_item ? m.lost_item.name : m.lost_item_id}" ↔ Found "${m.found_item ? m.found_item.name : m.found_item_id}" `
          )
        );
        heading.appendChild(
          el("span", confidenceBadgeClass(m.confidence_label), `${pct}% — ${m.confidence_label} confidence`)
        );
        row.appendChild(heading);
        if (m.why_matched) {
          row.appendChild(el("p", "muted", m.why_matched));
        }

        const ul = el("ul", "reason-list");
        (m.reasons || []).forEach((r) => {
          const li = el(
            "li",
            "",
            `${r.factor.toUpperCase()} (${Math.round(r.score * 100)}% × ${r.weight}): ${r.reason}`
          );
          ul.appendChild(li);
        });
        row.appendChild(ul);

        const canClaim = !m.claim_status || m.claim_status === "REJECTED" || m.claim_status === "PENDING";
        if (canClaim) {
          const btn = el("button", "btn btn-primary", "Claim & Verify Ownership");
          btn.type = "button";
          btn.addEventListener("click", () => openClaimVerification(m.id));
          row.appendChild(btn);
        } else {
          row.appendChild(el("span", "badge badge-neutral", `Claim status: ${m.claim_status}`));
        }
        matchesBox.appendChild(row);
      });
    }

    const claimsBox = document.getElementById("my-claims-list");
    clearNode(claimsBox);
    if (!claims.length) {
      claimsBox.appendChild(el("p", "muted", "No active claims."));
    } else {
      claims.forEach((c) => {
        const row = el("div", "list-row");
        row.appendChild(el("strong", "", `Claim #${c.id} (Match #${c.match_id}) `));
        row.appendChild(el("span", "badge badge-neutral", c.status));
        row.appendChild(el("p", "muted", `Attempts: ${c.attempts}/3 · Locked: ${c.is_locked ? "Yes" : "No"}`));
        const btns = el("div", "btn-row");
        if (c.status === "VERIFIED") {
          const hBtn = el("button", "btn btn-secondary", "Move to Handover");
          hBtn.type = "button";
          hBtn.addEventListener("click", () => advanceClaim(c.id, "handover"));
          btns.appendChild(hBtn);
        }
        if (c.status === "VERIFIED" || c.status === "HANDOVER") {
          const rBtn = el("button", "btn btn-primary", "Mark Recovered");
          rBtn.type = "button";
          rBtn.addEventListener("click", () => advanceClaim(c.id, "recover"));
          btns.appendChild(rBtn);
        }
        row.appendChild(btns);
        claimsBox.appendChild(row);
      });
    }

    const notifBox = document.getElementById("notifications-list");
    clearNode(notifBox);
    if (!notifications.length) {
      notifBox.appendChild(el("p", "muted", "No notifications yet."));
    } else {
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
          });
          row.appendChild(readBtn);
        }
        notifBox.appendChild(row);
      });
    }
  } catch (err) {
    showError(err.message);
  }
}

async function loadActivity() {
  const box = document.getElementById("activity-list");
  clearNode(box);
  if (!state.user) {
    box.appendChild(el("p", "muted", "Sign in to view multi-agent activity logs."));
    return;
  }
  try {
    const logs = await apiFetch("/api/audit-logs");
    if (!logs.length) {
      box.appendChild(el("p", "muted", "No agent events recorded yet."));
      return;
    }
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

async function loadAdminQueue() {
  const box = document.getElementById("admin-claims-list");
  const auditBox = document.getElementById("admin-audit-list");
  clearNode(box);
  clearNode(auditBox);

  try {
    const [claims, logs] = await Promise.all([
      apiFetch("/api/admin/claims"),
      apiFetch("/api/admin/audit-logs"),
    ]);

    if (!claims.length) {
      box.appendChild(el("p", "muted", "No claims in admin queue."));
    } else {
      claims.forEach((c) => {
        const card = el("article", "card");
        card.appendChild(el("h3", "", `Claim #${c.id} (Match #${c.match_id})`));
        card.appendChild(el("span", "badge badge-neutral", c.status));
        card.appendChild(
          el(
            "p",
            "muted",
            `Attempts: ${c.attempts}/3 | Last similarity: ${c.last_similarity_score ?? "N/A"}`
          )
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
          showStatus(`Claim #${c.id} approved by admin.`);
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
          showStatus(`Claim #${c.id} rejected by admin.`);
          await loadAdminQueue();
        });
        row.appendChild(approveBtn);
        row.appendChild(rejectBtn);
        card.appendChild(row);
        box.appendChild(card);
      });
    }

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

function bindEvents() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchSection(btn.dataset.section));
  });

  document.getElementById("browse-filter-form").addEventListener("submit", (e) => {
    e.preventDefault();
    state.page = 1;
    loadPublicItems();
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
      document.getElementById("private-details-group").classList.add("hidden");
      showStatus(
        `Report #${created.id} (${created.name}) submitted! Current status: ${created.status}.`
      );
      switchSection("dashboard");
    } catch (err) {
      showError(err.message);
    }
  });

  document.getElementById("btn-refresh-dashboard").addEventListener("click", loadDashboard);
  document.getElementById("btn-refresh-activity").addEventListener("click", loadActivity);
  document.getElementById("btn-refresh-admin").addEventListener("click", loadAdminQueue);

  document.getElementById("btn-load-demo").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/demo/load", { method: "POST" });
      showStatus(res.message || "Black-wallet demo scenario loaded! Sign in as student_a or student_b.");
      await loadPublicItems();
    } catch (err) {
      showError(err.message);
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  bindEvents();
  try {
    await loadMetadata();
  } catch (err) {
    showError(err.message);
  }
  await refreshCurrentUser();
  await loadPublicItems();
});
