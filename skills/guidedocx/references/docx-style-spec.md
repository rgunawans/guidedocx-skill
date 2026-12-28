# DOCX Visual Themes & Layout Specification

`scripts/build_docx.py` applies these rules to every document type. The layout is the same for all themes and lives in the script; change a rule here and there together. A theme is only a set of colors, in `templates/themes/<id>.json`, and the title and page header of a document type are in `templates/document-types/`.

## 1. Curated Word Color Themes

Use **Corporate Cobalt** unless the user names another theme or a custom hex color. The "Best For" column helps when the user asks for a recommendation; never pick a theme from it on your own. Do not mix palettes within the same document. Names are matched without regard to case, as `Slate & Steel` or `slate-and-steel`; "Technical Slate" is an alias of Slate & Steel. For another unknown name, tell the user which five exist.

| Theme Name | Best For | Primary (`Banner / H1 / Table Header`) | Accent (`Borders / Sub-accents`) | Subtitle / Soft Tint | Zebra Row Fill |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Corporate Cobalt** *(Default)* | Enterprise SaaS, ERP, Event & Admin Systems | `#1E3A8A` | `#2563EB` | `#DBEAFE` | `#F8FAFC` |
| **2. Slate & Steel** | Cybersecurity, DevOps, Server & Infrastructure Tools | `#0F172A` | `#334155` | `#E2E8F0` | `#F8FAFC` |
| **3. Emerald Operations** | Finance, Healthcare, Inventory & Field Logistics | `#065F46` | `#059669` | `#D1FAE5` | `#F4FBF8` |
| **4. Deep Teal & Cyan** | IoT, Hardware Kiosks, Analytics & Data Platforms | `#115E59` | `#0D9488` | `#CCFBF1` | `#F4FBFB` |
| **5. Amber & Charcoal** | Mobile Scanners, Retail POS & Industrial Workflows | `#1F2937` | `#D97706` | `#FEF3C7` | `#F9FAFB` |

### Semantic Callout Box Colors (Consistent Across All Themes)
- **`[SCREENSHOT PLACEHOLDER]`**: Background `#EFF6FF`, Left Border `#2563EB` (`sz="24"`), Title `#1E3A8A`.
- **Important Notes / Warnings**: Background `#FFFBEB`, Left Border `#D97706` (`sz="24"`), Title `#92400E`.
- **Support / Helpdesk**: Background `#F0FDF4`, Left Border `#16A34A` (`sz="24"`), Title `#166534`.

---

## 2. Typography & Page Geometry

- **Page Margins**: `0.8 inches` on all sides (Top, Bottom, Left, Right), leaving `6.9 inches` printable width on Letter (default) and `6.67 inches` on A4.
- **Font Family**: `Segoe UI` (primary) or `Calibri` (cross-platform fallback). Avoid mixing serif and sans-serif fonts.
- **Body Text**: `10.5 pt`, `#1F2937` dark charcoal (softer and cleaner than pure `#000000`), `1.15` line spacing, `4 pt` space after paragraphs.
- **Title Banner**: Full-width single-cell table (`6.9 inches`) filled with **Primary** color, generous cell padding (`top/bottom: 220 dxa`, `left/right: 240 dxa`), `20 pt` bold `#FFFFFF` title, and `11 pt` **Subtitle / Soft Tint** tagline.
- **Section Headings**:
  - `H1`: `14 pt` bold **Primary** color with a crisp bottom paragraph border (`sz="8"`, **Primary** color) and `keep_with_next = True`.
  - `H2`: `11.5 pt` bold `#0F172A` with `keep_with_next = True`.
- **Contents**: below the Revision History, a native Word table of contents of `H1` and `H2` with links. It has no page numbers, because they are only known after rendering; in Word, insert a new table of contents to add them.
- **Commands** (deployment guide only): `Consolas` `9 pt` on `#F1F5F9` with an **Accent** left border; values inside text use `Consolas` too.
- **Tables (Document Control, Role Matrix, FAQ)**:
  - Header row shaded with **Primary** color, bold `#FFFFFF` text (`9.5 pt`), `repeatHeader` enabled so headers repeat across page breaks.
  - Body rows alternating `#FFFFFF` and **Zebra Row Fill**, subtle horizontal borders (`#E2E8F0`, `sz="4"`), vertical borders omitted for a modern clean look, and cell padding (`top/bottom: 75 dxa`, `left/right: 110 dxa`).
  - Set `cantSplit` on table rows so rows never break awkwardly mid-sentence across pages.

---

## 3. Embedded Screenshots & Visual Framing

- **Desktop / Web UI**: Capture at fixed `1280x800` viewport (`full_page=False` unless height < `1200px`). Constrain width to max `6.3 inches` preserving aspect ratio.
- **Mobile / Android UI**: Capture portrait screen (`adb exec-out screencap -p`). Constrain width to `2.5` to `2.8 inches` (optionally placed side-by-side in a borderless 2-column table) so tall screens do not overflow pages.
- **Image Frame**: Apply a subtle `1 pt` `#CBD5E1` border around all embedded screenshots so light-themed screens remain distinct against white pages.
- **Fallback**: Use a `[SCREENSHOT: ...]` callout box whenever the app cannot be run safely, the user declines, or capture fails.

---

## 4. Headers & Footers

- **Header**: Right-aligned `8.5 pt` `#64748B` text showing `<APPLICATION NAME> — END-USER GUIDE`, `ADMINISTRATOR GUIDE`, or `DEPLOYMENT GUIDE` (suppressed on page 1 via `different_first_page_header_footer = True`).
- **Footer**: Centered `8.5 pt` `#64748B` text displaying `Application Version <X.Y.Z>  •  Document Revision <N.N>  •  Page X of Y` using native Word XML `PAGE` and `NUMPAGES` fields. When the application version is not declared, omit that part and show `Document Revision <N.N>  •  Page X of Y`.

---

## 5. Application Version & Document Revision

**Application Version** is the software being documented and comes only from the repository. **Document Revision** is the edition of the guide and has its own number. Never copy one into the other. Labels follow the document language; the order below does not change, because `docx-check` reads it.

**Document Control** (two columns, on the cover page below the title banner):

| Row | Value |
| :--- | :--- |
| Application Name | from the project manifest or UI |
| Application Version | detected value, or `Not declared in source repository` |
| Document Title | User Guide, Administrator Guide, or Deployment Guide |
| Document Revision | `1.0` for a new guide |
| Document Date | generation date, e.g. `28 December 2026` |
| Target User Roles | roles found in the code |

**Revision History** (directly below Document Control, one row per revision): `Document Revision`, `Date`, `Application Version`, `Summary of Changes`, `Author`.

**DOCX metadata** (`document.core_properties`): `version` = Document Revision, `comments` = the line `Application Version: <value>` in English, `title` = application name and document title. Do not use `revision`; Word counts saves there.

**Updating an existing guide**: run `docx-revision <existing docx>` and use the next revision it prints (`1.0` to `1.1`). Use the next major number (`2.0`) only when the user asks for it. Keep the earlier Revision History rows and add one. Detect the Application Version again and change it only if the repository now declares a different value. If no revision is recorded, look for one in the guide's own Document Control table; a guide that has none starts at `1.0`, and its old history rows, which recorded application versions, move to the Application Version column with `-` as their revision.
