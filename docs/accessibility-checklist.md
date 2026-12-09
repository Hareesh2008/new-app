# Accessibility Checklist (WCAG 2.1 AA)

| Criterion | Implementation in Lost & Found Detective | Verification |
| --- | --- | --- |
| **1.1.1 Non-text Content** | All uploaded item images have descriptive `alt` text (`Photo of <item>`). Decorative header/brand icons use `aria-hidden="true"`. | Manual & `app.js` check |
| **1.3.1 Info & Relationships** | Semantic landmarks (`<header>`, `<nav>`, `<main>`, `<aside>`, `<footer>`), heading hierarchy (`h1` -> `h2` -> `h3`), explicit `<label for>` on every input. | `tests/test_frontend.py` |
| **1.4.1 Use of Colour** | Match confidence ring and badges pair colour with numeric percentage (`86%`) and explicit text labels (`Strong match`, `Possible match`, `Weak match`). | `app/static/app.js` |
| **1.4.3 Contrast (>= 4.5:1)** | High-contrast palettes defined in CSS variables for both Light (`#0f172a` on `#f8fafc` > 15:1, `#1d4ed8` with `#ffffff` ~ 6.7:1) and Dark (`#f8fafc` on `#0b1120` > 16:1) themes. | `app/static/styles.css` |
| **1.4.4 Resize Text (200%)** | Relative `rem` typography and responsive CSS Grid / Flexbox layouts reflow without horizontal clipping at 200% zoom. | `app/static/styles.css` |
| **2.1.1 Keyboard** | All navigation buttons, stepper tabs, drag-and-drop photo zone (`tabindex="0"`, `Enter`/`Space`), Detective Bot drawer, and Match Detail modal (`Escape` to close) operate by keyboard alone. | `app/static/app.js` |
| **2.4.1 Bypass Blocks** | Skip-to-content link (`<a href="#main-content" class="skip-link">`) visible on focus. | `tests/test_frontend.py` |
| **2.4.7 Focus Visible** | Global `:focus-visible` 3px outline with 2px offset across both light and dark themes. | `app/static/styles.css` |
| **4.1.3 Status Messages** | ARIA live regions (`role="status" aria-live="polite"`, `role="alert" aria-live="assertive"`, toast region) announce matches, errors, and verification outcomes without stealing focus. | `app/static/index.html` |
| **2.3.3 / Motion** | `@media (prefers-reduced-motion: reduce)` disables ring transitions and smooth scrolling. | `app/static/styles.css` |
