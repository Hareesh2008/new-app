"use strict";

/**
 * Safe DOM helpers, reusable UI widgets, animated counters, score rings, timelines, and focus trapping.
 */

const STATUS_TIMELINE = [
  "REPORTED",
  "MATCHED",
  "CLAIM_PENDING",
  "VERIFIED",
  "HANDOVER",
  "RECOVERED",
];

export function prefersReducedMotion() {
  return Boolean(
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== null && text !== undefined) {
    node.textContent = String(text);
  }
  return node;
}

export function svgEl(tag, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, String(v)));
  return node;
}

export function clearNode(node) {
  while (node && node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

export function debounce(fn, waitMs = 250) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), waitMs);
  };
}

export function animateCounter(node, targetNumber, durationMs = 420) {
  if (!node) return;
  const end = Number(targetNumber) || 0;
  if (prefersReducedMotion() || end <= 0) {
    node.textContent = String(end);
    return;
  }
  const start = Number(node.textContent) || 0;
  if (start === end) {
    node.textContent = String(end);
    return;
  }
  const startedAt = performance.now();
  function tick(now) {
    const progress = Math.min(1, (now - startedAt) / durationMs);
    const eased = 1 - Math.pow(1 - progress, 3);
    node.textContent = String(Math.round(start + (end - start) * eased));
    if (progress < 1) {
      requestAnimationFrame(tick);
    } else {
      node.textContent = String(end);
    }
  }
  requestAnimationFrame(tick);
}

export function evaluatePasswordStrength(password) {
  if (!password) {
    return { level: "", label: "Use 8+ chars with letters, numbers, and a symbol." };
  }
  let score = 0;
  if (password.length >= 8) score += 1;
  if (password.length >= 12) score += 1;
  if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score += 1;
  if (/\d/.test(password)) score += 1;
  if (/[^A-Za-z0-9]/.test(password)) score += 1;

  if (password.length < 8 || score <= 1) {
    return { level: "weak", label: "Strength: Weak — use at least 8 characters." };
  }
  if (score === 2) {
    return { level: "fair", label: "Strength: Fair — add numbers or symbols." };
  }
  if (score === 3 || score === 4) {
    return { level: "good", label: "Strength: Good — strong campus password." };
  }
  return { level: "strong", label: "Strength: Strong — high entropy password." };
}

export function formatAgentStage(entry) {
  const actionMap = {
    REPORT_RECEIVED: "Processing new report",
    IMAGE_ANALYZED: "Analysing uploaded image",
    DESCRIPTION_ANALYZED: "Understanding item description",
    LOCATION_SCORED: "Comparing location and time",
    MATCH_SCORED: "Calculating match confidence",
    CLAIM_INITIATED: "Preparing ownership verification",
    VERIFICATION_COMPLETED: "Ownership verification checked",
    NOTIFICATION_SENT: "Sending notifications",
    HANDOVER_SCHEDULED: "Coordinating safe handover",
    ITEM_RECOVERED: "Marked item recovered",
  };
  const label = actionMap[entry.action] || String(entry.action || "Agent update").replace(/_/g, " ");
  return label;
}

export function showToast(message, isError = false) {
  const region = document.getElementById("toast-region");
  if (!region) return;
  const toast = el("div", isError ? "toast toast--error" : "toast", message);
  region.appendChild(toast);
  setTimeout(() => {
    toast.classList.add("toast--leaving");
    setTimeout(() => {
      if (toast.parentNode) {
        toast.parentNode.removeChild(toast);
      }
    }, 240);
  }, 4000);
}

export function showStatus(message) {
  const box = document.getElementById("live-status");
  const alertBox = document.getElementById("live-alert");
  if (alertBox) alertBox.classList.add("hidden");
  if (box) {
    box.textContent = message;
    box.classList.remove("hidden");
  }
  showToast(message, false);
}

export function showError(message) {
  const box = document.getElementById("live-alert");
  const statusBox = document.getElementById("live-status");
  if (statusBox) statusBox.classList.add("hidden");
  if (box) {
    box.textContent = message;
    box.classList.remove("hidden");
  }
  showToast(message, true);
}

export function showSkeletons(container, count = 3) {
  clearNode(container);
  for (let i = 0; i < count; i += 1) {
    container.appendChild(el("div", "skeleton"));
  }
}

export function renderEmptyState(container, title, subtitle, ctaLabel = "", onCta = null) {
  clearNode(container);
  const box = el("div", "empty-state");
  box.appendChild(el("h3", "empty-state__title", title));
  box.appendChild(el("p", "text-sm text-muted", subtitle));
  if (ctaLabel && typeof onCta === "function") {
    const btn = el("button", "btn btn--primary mt-8", ctaLabel);
    btn.type = "button";
    btn.addEventListener("click", onCta);
    box.appendChild(btn);
  }
  container.appendChild(box);
}

export function createScoreRing(score, confidenceLabel) {
  const pct = Math.round(score * 100);
  const labelText = pct >= 80 ? "Strong match" : pct >= 60 ? "Medium match" : "Low match";
  const wrap = el("div", "score-ring-wrap");

  const radius = 27;
  const circ = 2 * Math.PI * radius;
  const targetOffset = circ * (1 - Math.min(1, Math.max(0, score)));

  const svg = svgEl("svg", {
    class: "score-ring",
    viewBox: "0 0 68 68",
    role: "img",
    "aria-label": `${pct}% ${labelText}`,
  });
  svg.appendChild(svgEl("circle", { class: "score-ring__bg", cx: 34, cy: 34, r: radius }));
  const fgCircle = svgEl("circle", {
    class: "score-ring__fg",
    cx: 34,
    cy: 34,
    r: radius,
    "stroke-dasharray": circ.toFixed(2),
    "stroke-dashoffset": prefersReducedMotion() ? targetOffset.toFixed(2) : circ.toFixed(2),
  });
  svg.appendChild(fgCircle);

  if (!prefersReducedMotion()) {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        fgCircle.setAttribute("stroke-dashoffset", targetOffset.toFixed(2));
      });
    });
  }

  const txt = svgEl("text", { class: "score-ring__text", x: 34, y: 34 });
  txt.textContent = `${pct}%`;
  svg.appendChild(txt);
  wrap.appendChild(svg);

  const badgeCls =
    pct >= 80 || confidenceLabel === "High"
      ? "badge badge--success"
      : pct >= 60 || confidenceLabel === "Medium"
      ? "badge badge--warning"
      : "badge badge--danger";
  wrap.appendChild(el("span", badgeCls, `${pct}% · ${labelText}`));
  return wrap;
}

export function createStatusTimeline(currentStatus) {
  const ul = el("ul", "timeline");
  ul.setAttribute("aria-label", `Status timeline: currently ${currentStatus}`);
  const currentIdx = STATUS_TIMELINE.indexOf(currentStatus);
  STATUS_TIMELINE.forEach((step, idx) => {
    const cls =
      idx < currentIdx
        ? "timeline__step is-done"
        : idx === currentIdx
        ? "timeline__step is-current"
        : "timeline__step";
    const li = el("li", cls, step.replace("_", " "));
    if (idx === currentIdx) {
      li.setAttribute("aria-current", "step");
    }
    ul.appendChild(li);
  });
  return ul;
}

export function trapFocus(container, onEscape) {
  const selector =
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
  const prevFocus = document.activeElement;

  function onKeyDown(e) {
    if (e.key === "Escape") {
      e.preventDefault();
      onEscape();
      return;
    }
    if (e.key !== "Tab") return;
    const focusables = Array.from(container.querySelectorAll(selector)).filter(
      (node) => !node.classList.contains("hidden")
    );
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  container.addEventListener("keydown", onKeyDown);
  return () => {
    container.removeEventListener("keydown", onKeyDown);
    if (prevFocus && typeof prevFocus.focus === "function") {
      prevFocus.focus();
    }
  };
}
