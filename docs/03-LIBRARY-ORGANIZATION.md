# 03 — Library Organization

> Rules and conventions used to arrange the 4,546 PDFs in `library/`. Part of the [documentation set](00-INDEX.md) · related: [02 — NCTB Curriculum 2026](02-NCTB-CURRICULUM-2026.md) · [04 — Library Tree](04-LIBRARY-TREE.md)

## 1. Design principles

1. **Curriculum first.** The top of the tree mirrors the NCTB stages and the group system restored for 2026: Primary → Secondary → SSC → HSC → Scholarship.
2. **One canonical path per file.** Every PDF has exactly one location; the 4,550-row catalog maps onto 4,546 unique files (3 dead URLs, 1 duplicate path).
3. **Stable ASCII directory names.** Folders use English names with `_` separators and zero-padded numbers (`Class_01` … `Class_10`) so sorting is deterministic in Explorer, Finder and scripts.
4. **Readable file names.** Timestamps, random suffixes, redundant class/paper prefixes and underscores are removed; generic numbered files are renamed from their catalog chapter titles.
5. **Reversible provenance.** Every move is recorded in `logs/organize_map.json` (old path → new path); the original server path and URL stay in `catalog/manifest.csv` for every row.
6. **No clutter.** No empty folders, no partial files, no non-PDF files in `library/`, no prose docs outside `docs/`.

## 2. Hierarchy specification

| Level | Examples | Rule |
|---|---|---|
| 1 — Stage | `01_Primary`, `02_Secondary`, `03_SSC`, `04_HSC`, `05_Scholarship` | Numbered NCTB stage / exam family |
| 2 — Class / exam | `Class_01` … `Class_10`, `SSC_2026`, `SSC_2027_Supplement`, `SSC_2027_Test_Papers`, `HSC_Board_QA`, `HSC_Test_Papers`, `Class_05_Scholarship_2026`, `Class_08_Scholarship` | Zero-padded class or exam-year / resource family |
| 3 — Group / stream (SSC & HSC only) | `Common`, `Science`, `Business_Studies`, `Humanities`, `Optional` | Curriculum group; `Common` for shared subjects, `Optional` for Agriculture Studies and Home Science |
| 4 — Subject | `Mathematics`, `Bangla_1st_Paper`, `Physics`, `Religion_and_Moral_Education/Islam`, `Madrasa_Ibtedayi/Aqaid_and_Fiqh`, `Information_and_Communication_Technology` | NCTB subject name; religion and madrasa streams use a nested subject folder |
| 5 — Series / resource | `Panjeree`, `Lecture`, `Newton`, `Young_Learner`, `Perfection`, `Byakoron`, `Bashaniti`, `Edition_1`, `Edition_2`, `Suggestion`, `Test_Papers`, `Lecture_Test_Papers`, `Questions`, `Answers`, `Math_Supplement_2026`, `Made_Easy_Test_Paper`, `SSC_500_MCQ`, `SSC_Supplement_2026`, `Dakhil_Scholarship_Results_2026` | Publisher/series for class guides; resource type for exam material |
| 6 — Files | `01 - হিসাববিজ্ঞান পরিচিতি.pdf`, `বাংলা ১ম - কবিতা - অন্ধবধূ.pdf` | Cleaned chapter/paper title; see §5 |

## 3. Stage structures

### `01_Primary/` — Class 1–5 (674 PDFs)

- `Class_01/` … `Class_05/` → `Subject/` → optional series (`Panjeree`, `Lecture`) → PDFs.
- Subjects: `Bangla`, `English`, `Mathematics`, `Science`, `Bangladesh_and_Global_Studies`, `Religion_and_Moral_Education/{Islam,Hindu,Buddhist,Christian}`, `Madrasa_Ibtedayi/{Aqaid_and_Fiqh,Ad-durusul_Arabiyyah,Quran_Majid_and_Tajweed}`.
- Class 2 English keeps the old and new books apart: `English/English_for_Today`, `English/English_for_Today_Old`, `English/Language_and_Grammar`.
- Class 3 splits `Bangla/My_Bangla_Book` and `Bangla/Bangla_Grammar`; `English/English_for_Today` and `English/Grammar_and_Composition`.

### `02_Secondary/` — Class 6–10 (1,678 PDFs)

- `Class_06/` … `Class_10/` → `Subject/` → `Series/` → PDFs.
- Subjects: `Bangla_1st_Paper`, `Bangla_2nd_Paper`, `English_1st_Paper`, `English_2nd_Paper`, `Mathematics`, `Science`, `Bangladesh_and_Global_Studies`, `Information_and_Communication_Technology`, `Physical_Education_and_Health`, `Work_and_Life_Oriented_Education`, `Agriculture_Studies`, `Home_Science`, `Arts_and_Crafts`, `Physics`, `Chemistry`, `Biology`, `Higher_Mathematics`, `Geography_and_Environment`, `History_of_Bangladesh_and_World_Civilization`, `Religion_and_Moral_Education/{Islam,Hindu,Buddhist}`, `Madrasa_Dakhil/{Aqaid_and_Fiqh,Quran_Majid_and_Tajweed,Al-Lughatul_Arabiyyatul_Ittisaliyyah}`.
- Class 10 currently holds only `Mathematics/Suggestion` (17 PDFs).

### `03_SSC/` — SSC 2026, 2027 Supplement, 2027 Test Papers (1,299 PDFs)

| Folder | Structure |
|---|---|
| `SSC_2026/` | `<Group>/<Subject>/[Series]/` — `Common/` includes `SSC_500_MCQ/`, `SSC_Supplement_2026/`, `Mathematics/Math_Supplement_2026/`, `Mathematics/Made_Easy_Test_Paper/`, `English_2nd_Paper/Edition_2/`; `Dakhil_Scholarship_Results_2026/` sits at the exam root |
| `SSC_2027_Supplement/` | `<Group>/<Subject>/` — 23 subjects across `Common`, `Science`, `Business_Studies`, `Humanities`, `Optional` |
| `SSC_2027_Test_Papers/` | `<Group>/<Subject>/<Test_Papers\|Lecture_Test_Papers>/<Questions\|Answers>/NN - <title>.pdf` |

### `04_HSC/` — Board QA and Test Papers (840 PDFs)

| Folder | Structure |
|---|---|
| `HSC_Board_QA/` | `<Group>/<Subject>/NN - <title>.pdf` — 30 subject papers (1st/2nd papers separate) |
| `HSC_Test_Papers/` | `<Group>/<Subject>/<title>.pdf` — the same 30 subject papers |

Groups: `Common` (Bangla, English, ICT), `Science` (Physics, Chemistry, Biology, Higher Mathematics), `Business_Studies` (Accounting, Business Organization and Management, Finance Banking and Insurance, Production Management and Marketing), `Humanities` (History, Islamic History and Culture, Islamic Studies, Statistics), `Optional` (Agriculture Studies).

### `05_Scholarship/` (55 PDFs)

- `Class_05_Scholarship_2026/<Subject>/<file>.pdf` — 6 subject booklets (Bangla, English, Mathematics, Science, BGS, Islam).
- `Class_08_Scholarship/<Subject>/<file>.pdf` — 49 booklets (Bangla 9, English 18, Mathematics 8, Science 7, BGS 7).

## 4. Group taxonomy (SSC & HSC)

| Group | Meaning | Subjects in the library |
|---|---|---|
| `Common` | Taken by every student | Bangla 1st/2nd, English 1st/2nd, Mathematics, ICT, Religion and Moral Education |
| `Science` | Science group | Physics, Chemistry, Biology, Higher Mathematics, Bangladesh and Global Studies (SSC) |
| `Business_Studies` | Business Studies group | Accounting, Finance and Banking / Finance Banking and Insurance, Business Entrepreneurship, Business Organization and Management, Production Management and Marketing |
| `Humanities` | Humanities group | History / History of Bangladesh and World Civilization, Geography and Environment, Civics and Citizenship, Economics, Islamic History and Culture, Islamic Studies, Statistics, General Science |
| `Optional` | Optional (4th) subjects | Agriculture Studies, Home Science |

## 5. File naming rules

Applied by `tools/library_map.py` (used by both the organizer and the downloader):

1. **Sanitize** — zero-width characters removed; invalid Windows characters `<>:"/\|?*` replaced with spaces; trailing dots/spaces stripped.
2. **Strip timestamps** — patterns such as `_-_18-10-2026_05.31.29_PM`, `_-_01-10-2026_0_9783a43e`, `_18-10-2026_cdf27c85` are removed.
3. **Strip redundant prefixes** — `Class N-` / `Class_N-_`, `SSC 2026-` / `SSC_2026-_`, `SSC_Supplement_2027-_`, `1st_Paper_-_`, `2nd_Paper_-_`.
4. **Normalize separators** — `__` becomes ` - `, `_` becomes a space, spaces around dashes are collapsed, whitespace is collapsed.
5. **Generic numbered files → catalog titles** — in `*_boardqa` and `*_ssc27_testpaper` folders, names like `acc1.pdf`, `1.pdf`, `a_01.pdf`, `q_01.pdf` become `NN - <chapter title>.pdf` (zero-padded, title from `catalog/manifest.csv`).
6. **SSC 2027 test-paper split** — `q_*` files go to `Questions/`, `a_*` files go to `Answers/`, both under the paper series (`Test_Papers` or `Lecture_Test_Papers`).
7. **Length** — names capped at 140 characters, titles at 110; collisions get ` (2)`, ` (3)` … suffixes (none were needed in the final run).

Examples:

| Before (server mirror) | After (library) |
|---|---|
| `accounting1_boardqa/acc1.pdf` | `04_HSC/HSC_Board_QA/Business_Studies/Accounting_1st_Paper/01 - হিসাববিজ্ঞান পরিচিতি.pdf` |
| `class9/math9_newton/Class_9-_গণিত_-_অধ্যায়_১__বাস্তব_সংখ্যা_-_27-09-2026_05.44.46_PM.pdf` | `02_Secondary/Class_09/Mathematics/Newton/গণিত - অধ্যায় ১ - বাস্তব সংখ্যা.pdf` |
| `math_ssc27_testpaper/q_01.pdf` | `03_SSC/SSC_2027_Test_Papers/Common/Mathematics/Test_Papers/Questions/01 - সূচিপত্র ও মানবণ্টন.pdf` |
| `class4/bangla4_panjaree/Class_4-_আমার_বাংলা_বই_-_পাঠ_১__রূপময়_বাংলাদেশ_-_26-06-2026_07.19.53_PM.pdf` | `01_Primary/Class_04/Bangla/Panjeree/আমার বাংলা বই - পাঠ ১ - রূপময় বাংলাদেশ.pdf` |
| `class5_vritti_shohayika_2026/03_gonit.pdf` | `05_Scholarship/Class_05_Scholarship_2026/Mathematics/03_gonit.pdf` |

## 6. Server-folder mapping

`tools/library_map.py` holds `FOLDER_MAP` — **274 entries** mapping every source folder under the app's `/uploads/pdfs/books/` to its target folder in `library/`. The mapping is exhaustive: `organize_library.py --dry-run` verifies every leaf folder has a target (no unmapped folders, no orphan targets).

Mapping logic:

- Top-level exam folders (`*_boardqa`, `*_hsctextpaper`, `*_ssc27_testpaper`, `*_lecture_ssc27_testpaper`, `*_scholership`) map by subject to the SSC/HSC/scholarship branch.
- Class folders (`class1` … `class10`) map subfolder-by-subfolder (e.g. `class9/math9_newton` → `02_Secondary/Class_09/Mathematics/Newton`).
- `ssc2026/*` and `sscsupplement2027/*` map subfolder-by-subfolder into `03_SSC/SSC_2026/` and `03_SSC/SSC_2027_Supplement/`.
- `class5_vritti_shohayika_2026` is handled per file (`CLASS5_SCHOLARSHIP_FILES`) because the six PDFs are one booklet per subject.

## 7. Special cases & resolutions

| Case | Resolution |
|---|---|
| Catalog typo `/uploads/pdfs/bookus/class1/…পাঠ ২.pdf` (HTTP 404) | Normalized to `/books/`; file already existed via the canonical `/books/` row → manifest status `duplicate-path` |
| Empty `pdfs/bookus/class1/…` folder from the failed typo download | Removed with the raw mirror |
| 3 dead `class8/bangla2nd8_lecture` URLs (HTTP 404) | Manifest status `missing-server-404`; newer `(২)` editions in the same folder are on disk |
| `class9/bangla1st9_*` and `class10` overlaps with class 9-10 shared books | Kept under their source class folder; the app's own class assignment is preserved |
| `class6/গণিত2`, `class6/বাংলা১ম2`, `class6/বাংলা১ম(২)2` (no publisher in folder name) | Neutral series names `Edition_1` / `Edition_2` |
| Non-ASCII / Arabic chapter names | Preserved in file names; folders stay ASCII |
| Duplicate target names | Resolved with ` (2)` suffix; final run required none |

## 8. Re-running the organization

```powershell
# expects a raw server mirror in pdfs/books/ (the state before organization)
python tools/organize_library.py --dry-run     # plan: file count, target dirs, longest path, samples
python tools/organize_library.py --execute     # move + rename, writes logs/organize_map.json, removes empty pdfs/
```

The downloader (`tools/download_all.py`) uses the same `library_map.target_relpath()` function, so a fresh download lands directly in the organized tree without a separate organization pass.

## 9. Quick statistics

| Metric | Value |
|---|---|
| `FOLDER_MAP` entries | 274 |
| Folders holding PDFs directly | 299 (292 terminal + 7 with subfolders) |
| Total directories in `library/` | 453 |
| Unique files / catalog rows | 4,546 / 4,550 |
| Series/resource folders (largest) | Panjeree 871 · Newton 434 · Lecture 381 · Test_Papers/Answers 210 · Test_Papers/Questions 183 · Lecture_Test_Papers/Answers 175 · Lecture_Test_Papers/Questions 135 · Young_Learner 87 · Edition_2 60 · Perfection 50 |
