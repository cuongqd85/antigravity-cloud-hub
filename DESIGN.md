# DESIGN.md — Boss Anti (Antigravity Cloud Hub) Command Center

## 1. Aesthetic Direction & Principles
Boss Anti adopts a **Command Center** aesthetic inspired by **Linear**, **Vercel**, and **Raycast**:
- **Crisp geometry & hairline borders**: `1px` subtle borders (`--border-subtle`) over flat/elevated neutral surfaces instead of heavy drop shadows or noisy gradients.
- **High information density without clutter**: Progressive disclosure — show essential status, token meter, and primary action at a glance; tuck secondary controls (shift handoff, edit/delete, cooldown presets) inside clean expandable panels or drawers.
- **Tabular precision**: Every KPI count, token percentage, cooldown timer, and task ratio uses `tabular-nums` so numbers align cleanly across cards and tables.
- **Monospace clarity for technical artifacts**: GitHub `owner/repo@branch`, commit SHAs, masked API keys (`AQ.xxxx...yyyy`), and handoff prompts render in monospace with 1-click copy.
- **Zero-error resilience**: Explicit empty states, inline validation, non-blocking toast notifications, and clear recovery actions when Secrets/Supabase/GitHub/Gemini are unconfigured or offline.

---

## 2. Color System & Theme Modes (`color-scheme: light dark`)
Root CSS sets `color-scheme: light dark` and switches semantic tokens cleanly via `[data-theme="light"]` / `[data-theme="dark"]` (with `system` respecting `prefers-color-scheme`):

| Token | Light Mode | Dark Mode | Purpose |
| :--- | :--- | :--- | :--- |
| `--bg-canvas` | `#f8fafc` | `#09090b` | Primary viewport background |
| `--bg-surface` | `#ffffff` | `#111114` | Cards, sidebar, modals, top bar |
| `--bg-elevated` | `#f1f5f9` | `#18181b` | Inputs, code blocks, hover rows |
| `--border-subtle` | `#e2e8f0` | `#27272a` | Hairline dividers & card borders |
| `--border-strong` | `#cbd5e1` | `#3f3f46` | Focus outlines & active controls |
| `--text-primary` | `#0f172a` | `#fafafa` | Headings & primary labels |
| `--text-secondary` | `#475569` | `#a1a1aa` | Metadata, captions, secondary text |
| `--text-muted` | `#64748b` | `#71717a` | Placeholders & subtle hints |
| `--accent` | `#2563eb` | `#3b82f6` | Primary CTAs & active selection |
| `--status-ready` | `#16a34a` | `#22c55e` | Ready accounts / healthy checks |
| `--status-busy` | `#2563eb` | `#60a5a6` / `#3b82f6` | Active running shift |
| `--status-cooldown` | `#dc2626` | `#ef4444` | Token cooldown / critical alert |
| `--status-warn` | `#d97706` | `#f59e0b` | Paused / moderate token usage (`61-85%`) |

---

## 3. Typography & Spatial Rhythm
- **Display & UI Sans**: `'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif`
- **Code & Technical Identifiers**: `'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, monospace`
- **Scale**:
  - Topbar Title: `15px` (`font-weight: 600`, `-0.015em`)
  - Section Heading: `18px` (`font-weight: 600`)
  - Card Title: `15px` (`font-weight: 600`)
  - KPI Figure: `24px` (`font-weight: 700`, `font-variant-numeric: tabular-nums`)
  - Body / Form Control: `13.5px–14px`
  - Metadata / Pill / Badge: `11.5px–12px`
- **Spacing**: `4px` base unit (`8px`, `12px`, `16px`, `20px`, `24px`). Card padding `16px`, grid gaps `12px–16px`, border radius `10px` (cards), `8px` (buttons/inputs), `9999px` (status pills).

---

## 4. Layout Architecture (4-View Command Center)
### App Shell
1. **Left Sidebar (`260px` desktop, slide-over drawer on mobile)**:
   - Brand header (`Boss Anti · Cloud Hub`)
   - Compact 3-stat pill strip: `Ready` / `Busy` / `Cooldown`
   - Active Project selector (shared across Kanban & AI Director)
   - AI Model selector + "Sync Models from Key" action
   - Connection Health Check panel (`Supabase`, `GitHub`, `Gemini AI`)
   - Refresh Data & Sign Out actions
2. **Sticky Top Command Bar (`52px`)**:
   - Active project badge, active Gemini Key count + model badge, Vietnam time (`UTC+7`)
   - Quick theme toggle (`System / Light / Dark`) & keyboard shortcut hint
3. **Navigation Tabs (`1`–`4`)**:
   - **Tab 1 · Dự án**: 4 KPI cards (`Tổng dự án`, `Đang triển khai`, `Đang có nick chạy`, `Tiến độ thẻ việc`), collapsible GitHub scanner/sync & manual project creation, status filter + instant search + `Cards` / `Table` view toggle, clean project cards with shift handoff, commit inspector, and copyable Antigravity prompts.
   - **Tab 2 · Kanban & PLAN.md**: Project progress bar, inline task composer, 3-column Kanban (`Cần làm`, `Đang làm`, `Đã xong`) with 1-click directional moves & edit/delete, plus `PLAN.md` push/pull/live Markdown editor.
   - **Tab 3 · Tài khoản & Token**: 5 KPI cards (including avg token %), filter + search, crisp token usage bar (`<=60%` green, `61–85%` amber, `>85%` red), context-aware primary action (assign project / finish shift / unlock early), quick `%` buttons (`0/25/50/75/100`), and cooldown presets (`30p/60p/90p/3h/custom`).
   - **Tab 4 · Giám đốc AI**: Collapsible Gemini Key Vault & Diagnostics (masked keys only, toggle Secrets keys, add single/bulk Web keys, per-key & batch diagnostics), GitHub context toggle (`PLAN.md` + tree <= 150 paths), 1-click starter prompts, conversational chat with 1-click `Tách Kanban` & `Ghi nối PLAN.md`.

---

## 5. Modern Web Guidance & Security Guardrails
- **Accessibility**: Semantic landmarks (`<aside>`, `<header>`, `<nav>`, `<main>`), explicit `aria-label` on icon buttons, visible `:focus-visible` ring, WCAG AA contrast across both light & dark themes.
- **Security & Secret Hygiene**:
  - FastAPI backend binds strictly to `127.0.0.1:8767`.
  - CORS strictly restricted via regex `^https?://(localhost|127\.0\.0\.1)(:\d+)?$` with `allow_credentials=False`.
  - Raw API keys, `SUPABASE_KEY`, `GITHUB_TOKEN`, and `APP_PASSWORD` are **never** returned in any HTTP response; all keys are masked server-side via `mask_api_key()`.
  - Login gate uses `hmac.compare_digest` and an in-memory/signed session token (`X-Hub-Token`) rather than exposing passwords in client storage.
