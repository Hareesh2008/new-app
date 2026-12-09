"use strict";

/**
 * Fetch wrapper with same-origin HttpOnly cookies and clean error handling.
 */
export async function apiFetch(url, options = {}) {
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
    let detail = `Request failed (${res.status})`;
    if (data && typeof data.detail === "string") {
      detail = data.detail;
    } else if (data && Array.isArray(data.detail) && data.detail[0]?.msg) {
      detail = data.detail[0].msg;
    }
    throw new Error(detail);
  }
  return data;
}

/**
 * Prevent double submits by applying loading state to a button during async work.
 */
export async function withLoading(button, task) {
  if (!button) {
    return task();
  }
  const prevDisabled = button.disabled;
  button.disabled = true;
  button.classList.add("btn--loading");
  try {
    return await task();
  } finally {
    button.disabled = prevDisabled;
    button.classList.remove("btn--loading");
  }
}
