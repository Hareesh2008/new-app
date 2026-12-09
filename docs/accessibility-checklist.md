# Accessibility Checklist (WCAG 2.1 AA)

| Criterion | Implementation in Lost & Found Detective | Verification |
| --- | --- | --- |
| **1.1.1 Non-text Content** | All uploaded item images have descriptive `alt` text (`Photo of <item>`). Inline SVG sprite icons use `aria-hidden="true"`. | `tests/test_frontend.py` |
| **1.3.1 Info & Relationships** | Semantic landmarks (`<header>`, `<nav>`, `<main>`, `<aside>`, `<footer>`), one `<h1>` per template, explicit `<label for>` on every input/select/textarea. | `tests/test_frontend.py` |
| **1.4.1 Use of Colour** | Match confidence ring and badges pair colour with numeric percentage (`86%`) and explicit text labels (`Strong match`, `Possible match`, `Weak match`). | `app/static/js/ui.js` |
| **1.4.3 Contrast (>= 4.5:1)** | High-contrast palettes defined in CSS tokens for both Light (`#0f172a` on `#f8fafc` > 15:1, `#3730a3` with `#ffffff` > 8.5:1) and Dark (`#f8fafc` on `#0b1120` > 16:1) themes. | `app/static/css/tokens.css` |
| **1.4.4 Resize Text & 320px** | Relative `rem` typography, `overflow-x: hidden`, breakpoints at 480/768/1024/1280, fluid grids, and stacked table cards prevent horizontal overflow from 320px up and at 200% zoom. | `app/static/css/base.css`, `pages.css` |
| **2.1.1 Keyboard & Focus Trap** | All interactive elements >= `44x44px`; arrow keys switch tabs; stepper, dropzone (`Enter`/`Space`), Match modal, and Detective Bot drawer trap focus and restore on `Escape`. | `app/static/js/app.js`, `ui.js`, `bot.js` |
| **2.4.1 Bypass Blocks** | Skip-to-content link (`<a href="#main-content" class="skip-link">`) visible on focus. | `tests/test_frontend.py` |
| **2.4.7 Focus Visible** | Global `:focus-visible` 3px outline with 2px offset across both light and dark themes. | `app/static/css/base.css` |
| **4.1.3 Status Messages** | ARIA live regions (`role="status" aria-live="polite"`, `role="alert" aria-live="assertive"`, toast region) announce matches, errors, and verification outcomes without stealing focus. | `app/static/index.html` |
| **2.3.3 / Motion** | `@media (prefers-reduced-motion: reduce)` disables ring transitions, skeleton shimmer, and fade animations. | `app/static/css/base.css` |
