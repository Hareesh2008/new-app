# UI Component Library (`app/static/css/components.css`)

All components use CSS custom properties from `app/static/css/tokens.css`, follow an 8px spacing scale (`4/8/12/16/24/32/48/64`), maintain >= 4.5:1 contrast in light and dark themes, and enforce `44x44px` minimum touch targets.

| Component | Classes | Purpose & Accessibility |
| --- | --- | --- |
| **Button** | `.btn`, `.btn--primary`, `.btn--secondary`, `.btn--ghost`, `.btn--danger`, `.btn--accent`, `.btn--loading` | Min `44x44px` target, disabled & loading states prevent double submit. |
| **Form Field** | `.field`, `.field__label`, `.field__control`, `.field__help`, `.field__error` | Paired `<label for>` + `aria-describedby` for helper and inline error text. |
| **Card** | `.card`, `.card__header` | Subtle 1px border (`--border`), `--radius-card` (`12px`), soft `--shadow-1`. |
| **Badge & Chip** | `.badge`, `.badge--success`, `.badge--warning`, `.badge--danger`, `.badge--info`, `.badge--neutral`, `.chip` | Semantic status indicators paired with explicit text labels (never colour alone). |
| **Tabs** | `.tabs`, `.tab-btn` | Supports `aria-selected`, keyboard arrow navigation (`ArrowLeft`/`ArrowRight`). |
| **Modal / Bottom Sheet** | `.modal-backdrop`, `.modal-dialog` | Full-width bottom sheet on mobile (`< 768px`), centered dialog on desktop; `Escape` + focus trap. |
| **Toast** | `.toast-region`, `.toast`, `.toast--error` | Non-blocking `aria-live="polite"` notifications. |
| **Tooltip** | `.tooltip-trigger`, `.tooltip-text` | Accessible inline helper metadata. |
| **Avatar** | `.avatar` | Circular user initial badge (`36px`). |
| **Skeleton Loader** | `.skeleton` | Animated placeholder disabled under `prefers-reduced-motion`. |
| **Progress Stepper** | `.stepper`, `.stepper__item`, `.is-active` | Keyboard-navigable 3-step report flow with `aria-current="step"`. |
| **Timeline** | `.timeline`, `.timeline__step`, `.is-done`, `.is-current` | 6-stage lifecycle indicator (`Reported` through `Recovered`) with screen-reader label. |
| **Empty State** | `.empty-state`, `.empty-state__title` | Friendly guidance and clear primary CTA. |
| **Responsive Table** | `.data-table` | Standard table on desktop, stacked card rows below `768px`. |
| **Pagination** | `.pagination` | Previous / Next controls with page & total count announcement. |
| **Score Ring** | `.score-ring`, `.score-ring__bg`, `.score-ring__fg`, `.score-ring__text` | Animated SVG match percentage ring paired with text confidence badge. |
