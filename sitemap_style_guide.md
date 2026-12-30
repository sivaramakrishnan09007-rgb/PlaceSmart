# Place Smart — Sitemap & Style Guide

> **Note:** All sample student records, scores, drives, and metrics in this specification and prototype are clearly labelled **Sample Data** for UI/UX demonstration.

---

## 1. Sitemap & Information Architecture

The system is organized into four role-based zones sharing a unified academic design language. Authenticated zones use the persistent **Dark Blue Sidebar + White Top Bar** shell, collapsing into a slide-in drawer below `992px`.

### 1.1 Public Zone (Top Navigation Shell, No Sidebar)
| Route | Screen | Primary Purpose |
| :--- | :--- | :--- |
| `/` | **Landing** | Program overview, placement highlights, eligibility criteria summary, and role-based sign-in entry. |
| `/login` | **Login** | Institutional email & password sign-in with role detection (Student / Placement Incharge / Super Admin) and password-reset link. |
| `/register` | **Registration** | Student onboarding form (register number, department, batch, college email, mobile number, and password). |

### 1.2 Student Zone (`/student/*`)
| Route | Screen | Primary Purpose |
| :--- | :--- | :--- |
| `/student/dashboard` | **Student Dashboard** *(Active)* | Overall score card (`0.30 A + 0.30 T + 0.20 R + 0.10 C + 0.10 V`), department rank, profile completion %, Chart.js analytics, verification tasks, and company drive eligibility. |
| `/student/profile` | **Profile & Academics** | Personal details, semester-wise SGPA/CGPA, backlog history, and academic transcript summary. |
| `/student/resume` | **Resume Review** | Resume upload, ATS/completeness checklist, Incharge feedback comments, and version history. |
| `/student/certificates` | **Certificates** | Upload and track verification status (`Pending`, `Approved`, `Rejected`) for technical & course certificates. |
| `/student/activities` | **Activities** | Log hackathons, internships, leadership, and co-curricular points contributing to the placement score. |
| `/student/tests` | **Test List** | Scheduled, active, and completed aptitude/technical mock & selection tests. |
| `/student/tests/<id>/take` | **Test Window** | Distraction-free exam UI with countdown timer, question palette, mark-for-review, autosave indicator, and submit confirmation modal. |
| `/student/results` | **Results** | Detailed test scorecards, section-wise accuracy, percentile, and answer key review. |
| `/student/drives` | **Company Drives** | Browse recruiting companies, view `Eligible` / `Not Eligible (with reasons)` badges, and apply/track drive stages. |

### 1.3 Placement Incharge Zone (`/officer/*`)
| Route | Screen | Primary Purpose |
| :--- | :--- | :--- |
| `/officer/dashboard` | **Incharge Dashboard** | Batch readiness KPIs, pending verifications, active drives, department placement doughnut & comparison charts. |
| `/officer/students` | **Student List** | Searchable, filterable, sortable, paginated student directory (cards on mobile) with quick eligibility & score view. |
| `/officer/students/<id>` | **Student Profile** | Full 360° student academic, test, certificate, and drive history view. |
| `/officer/verifications` | **Verification Queue** | Split-pane document preview beside Approve / Reject panel with mandatory rejection reason. |
| `/officer/tests/builder` | **Test Builder** | Create/edit tests, question bank, section weights, duration, and target departments. |
| `/officer/drives` | **Company Drives** | Manage company criteria (min CGPA, max backlogs, branches), deadlines, and drive rounds. |
| `/officer/shortlist` | **Ranking & Shortlist** | Auto-ranked candidate list per drive using composite score formula, with shortlist export & notifications. |
| `/officer/reports` | **Reports** | Department-wise placement analytics, offer distribution, and downloadable institutional summaries. |

### 1.4 Super Admin Zone (`/admin/*`)
| Route | Screen | Primary Purpose |
| :--- | :--- | :--- |
| `/admin/weights` | **Score Weights** | Configure composite placement score formula weights (Academics, Tests, Certificates, Activities, Resume) summing to 100%. |
| `/admin/departments` | **Departments** | Manage academic departments, degree programs, batch years, and intake capacities. |
| `/admin/officers` | **Incharge Accounts** | Provision, assign department scopes, and activate/deactivate Placement Incharge accounts. |
| `/admin/audit-log` | **Audit Log** | Immutable, filterable log of weight changes, verification decisions, drive edits, and login events. |

---

## 2. Style Guide

### 2.1 Color Palette (WCAG AA >= 4.5:1 Verified)
| Token | Hex | Usage |
| :--- | :--- | :--- |
| `--color-navy` | `#0B2A5B` | Primary sidebar background, primary brand headings, high-trust buttons |
| `--color-navy-hover` | `#143D7A` | Sidebar active/hover item, primary button hover |
| `--color-accent` | `#2563EB` | Interactive links, active tabs, focus rings, primary chart series |
| `--color-bg` | `#F5F7FB` | Page canvas background |
| `--color-surface` | `#FFFFFF` | Cards, top bar, modals, tables |
| `--color-border` | `#DDE3EE` | Hairline card/table/input borders |
| `--color-text` | `#152033` | Primary body & heading text (`15.8:1` on white) |
| `--color-muted` | `#5B667A` | Secondary labels, captions, table metadata (`5.8:1` on white) |
| `--color-success` | `#157F3B` | `Approved` / `Eligible` / `Placed` status (paired with check icon) |
| `--color-warning` | `#9A6700` | `Pending` / `In Review` status (paired with clock icon) |
| `--color-danger` | `#B42318` | `Rejected` / `Not Eligible` / `Alert` status (paired with x/warning icon) |

### 2.2 Typography & Spacing
- **Font Family:** `'Inter', 'Segoe UI', Arial, sans-serif` (tabular numerals `font-variant-numeric: tabular-nums` on all scores, ranks, percentages, and dates).
- **Type Scale:**
  - `H1` Page Title: `28px` (`1.75rem`), weight `700`, line-height `1.25`
  - `H2` Section / Card Title: `22px` (`1.375rem`), weight `600`, line-height `1.3`
  - `H3` Subheading / Widget Title: `18px` (`1.125rem`), weight `600`, line-height `1.35`
  - `Body`: `16px` (`1rem`), weight `400`, line-height `1.5`
  - `Small / Meta`: `14px` (`0.875rem`), weight `500`
- **Spacing Scale:** `4px`, `8px`, `12px`, `16px`, `24px`, `32px`.
- **Shape & Elevation:** Card border-radius `10px`, border `1px solid #DDE3EE`, soft shadow `0 2px 8px rgba(11, 42, 91, 0.06)`. No heavy gradients or decorative clutter.

### 2.3 Layout & Responsiveness (`360px` to `1920px`)
- **Desktop (`>= 992px`):** Fixed `260px` dark blue (`#0B2A5B`) sidebar on the left; fluid main column with sticky `64px` white top bar (`#FFFFFF`) containing page breadcrumb/title, notifications dropdown, and user profile menu.
- **Mobile & Tablet (`< 992px`):** Sidebar collapses into a slide-in offcanvas drawer triggered from the top bar hamburger button.
- **Tables:** Full sortable/filterable/paginated table on `>= 768px`; automatically switches to stacked accessible cards on `< 768px`.

### 2.4 Accessibility & Quality Standards
- **Never color alone:** Every status badge (`Pending`, `Approved`, `Rejected`, `Eligible`, `Not Eligible`) pairs a distinct icon + explicit text label.
- **Keyboard & Focus:** All interactive controls have a visible `2px solid #2563EB` (`2px` offset) `:focus-visible` ring and full keyboard navigation.
- **System States:** Every data view supports **Empty**, **Loading** (skeleton/spinner), **Error** (with retry action), and **Success** (toast/banner) states.

### 2.5 Template & Asset Architecture
- `templates/base.html` — Shared Jinja2 layout shell (Bootstrap 5 + `theme.css` + `layout.js`).
- `templates/student/dashboard.html` — Extends `base.html` with Student Dashboard blocks.
- `static/css/theme.css` — Single unified stylesheet for all tokens, shell, cards, badges, and responsive rules.
- `static/js/layout.js` — Sidebar drawer, dropdown keyboard handling, and UI state helpers.
- `static/js/student-dashboard.js` — Chart.js initialization and interactive table search/filter/sort/pagination.
