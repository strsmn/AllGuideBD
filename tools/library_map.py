#!/usr/bin/env python3
"""Guide Book BD — canonical mapping from the app's server layout to the library tree.

This module is the single source of truth for *where every PDF belongs*. It is
imported by both the bulk downloader (``download_all.py``) and the one-off
reorganizer (``organize_library.py``), so a freshly downloaded file lands in
exactly the same place as a file migrated from the old server mirror.

Source layout (what the app/API serves)
---------------------------------------
``/uploads/pdfs/books/<folder>/<file>.pdf``
where ``<folder>`` is either a flat exam folder (``accounting1_boardqa``) or a
class folder with a sub-folder (``class9/math9_newton``).

Target layout (what lives under ``library/``)
---------------------------------------------
``<stage>/<class-or-exam>/[<group>/]<subject>/[<series-or-resource>/]<file>.pdf``

Public API
----------
* :data:`FOLDER_MAP` — 274 server-folder -> library-folder entries.
* :data:`CLASS5_SCHOLARSHIP_FILES` — per-file subject map for the Class 5
  scholarship booklet (one folder containing one PDF per subject).
* :func:`normalize_pdf_path` — canonicalises the known ``/bookus/`` typo.
* :func:`split_pdf_path` — returns ``(folder_key, basename)`` and rejects
  anything that is not a books PDF path.
* :func:`legacy_mirror_relpath` — reconstructs the path the original downloader
  wrote under ``pdfs/`` (used by ``organize_library.py`` to match a raw mirror
  against the catalog).
* :func:`clean_title` / :func:`clean_filename` — deterministic name cleanup.
* :func:`target_relpath` — the mapping function itself.
* :func:`validate_mapping` — invariant checks over the map (no duplicates,
  safe characters, allowed stage prefixes).
* :func:`_self_test` — asserts on known inputs; runs when executed directly.

Design rules
------------
1. Pure functions only — no filesystem access, no globals mutated.
2. Deterministic — the same ``(pdf_path, title)`` always yields the same path.
3. Strict — malformed paths or unknown folders raise ``ValueError``/``KeyError``
   instead of silently producing a wrong location.
4. Windows-safe — every path segment avoids reserved names and illegal chars;
   file names are capped so the full path stays comfortably under MAX_PATH.

Run ``python tools/library_map.py`` to execute the self-test.
"""
from __future__ import annotations

import hashlib
import re
from typing import Final

__all__ = [
    "FOLDER_MAP",
    "CLASS5_SCHOLARSHIP_FILES",
    "STAGE_PREFIXES",
    "clean_title",
    "clean_filename",
    "normalize_pdf_path",
    "split_pdf_path",
    "legacy_mirror_relpath",
    "target_relpath",
    "validate_mapping",
]

# ---------------------------------------------------------------------------
# 1. Constants
# ---------------------------------------------------------------------------

#: Prefix the API uses for every PDF (the app database stores relative paths).
BOOKS_PREFIX: Final[str] = "/uploads/pdfs/books/"

#: Known typo in the app database: one row says ``/uploads/pdfs/bookus/...``
#: while the real file lives under ``/uploads/pdfs/books/...``. Normalised to
#: BOOKS_PREFIX everywhere in this module.
BOOKUS_PREFIX: Final[str] = "/uploads/pdfs/bookus/"

#: Allowed first path components under ``library/`` (ordered stages).
STAGE_PREFIXES: Final[tuple[str, ...]] = (
    "01_Primary",
    "02_Secondary",
    "03_SSC",
    "04_HSC",
    "05_Scholarship",
)

#: Maximum length (characters) of a cleaned chapter/paper title used in a name.
MAX_TITLE_LEN: Final[int] = 110

#: Maximum length (characters) of a cleaned file stem (excluding ".pdf").
MAX_STEM_LEN: Final[int] = 140

#: Maximum length (characters) of a legacy path segment (mirrors the original
#: downloader's ``safe_seg`` so a raw mirror can be matched file-for-file).
MAX_LEGACY_SEGMENT_LEN: Final[int] = 120

#: Windows reserved device names (case-insensitive, checked on the stem).
_WINDOWS_RESERVED: Final[frozenset[str]] = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
)

# ---------------------------------------------------------------------------
# 2. Regexes used for filename cleanup
# ---------------------------------------------------------------------------

# Generic numbered file names such as ``acc1.pdf``, ``1.pdf``, ``bio2_10.pdf``,
# ``bom10.pdf``. Group 1 is the numeric part. Used only in *_boardqa folders.
GENERIC_RE: Final[re.Pattern[str]] = re.compile(r"^(?:[A-Za-z]{1,8}_?)?(\d+)\.pdf$", re.IGNORECASE)

# SSC 2027 test-paper files: ``q_01.pdf`` (question paper) and ``a_01.pdf``
# (answer key). Group 1 = a|q, group 2 = number.
SSC27_QA_RE: Final[re.Pattern[str]] = re.compile(r"^([aq])_(\d+)\.pdf$", re.IGNORECASE)

# Trailing timestamp/hash noise added by the app's PDF generator, e.g.
#   "_-_18-10-2026_05.31.29_PM"
#   "_-_01-10-2026_0_9783a43e"
#   "_18-10-2026_cdf27c85"
#   " - 16-06-2026 12.02.52 PM"
TS_RE: Final[re.Pattern[str]] = re.compile(
    r"[\s_-]*\d{1,2}[-_.]\d{1,2}[-_.]\d{4}"
    r"(?:[\s_-]+\d{1,2}[.]\d{2}[.]\d{2}[\s_-]*(?:AM|PM))?"
    r"(?:[\s_-]+(?:0_)?[0-9a-f]{8})?$",
    re.IGNORECASE,
)

# Redundant leading prefixes (class/paper/year already encoded by the folder).
PREFIX_RES: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"^Class[\s_]*[0-9\u09e6-\u09ef]+[\s_]*-[\s_]*"),
    re.compile(r"^SSC[\s_]*Supplement[\s_]*2027[\s_]*-[\s_]*", re.IGNORECASE),
    re.compile(r"^SSC[\s_]*2026[\s_]*-[\s_]*", re.IGNORECASE),
    re.compile(r"^(?:1st|2nd)_Paper[\s_]*-[\s_]*", re.IGNORECASE),
)

# Characters that are illegal in Windows file names (also covers control chars).
INVALID_RE: Final[re.Pattern[str]] = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

# Invisible formatting characters found in some catalog titles/file names.
ZERO_WIDTH_RE: Final[re.Pattern[str]] = re.compile(r"[\u200b-\u200f\ufeff]")

# Collapse runs of whitespace.
SPACE_RE: Final[re.Pattern[str]] = re.compile(r"\s+")

# ---------------------------------------------------------------------------
# 3. The folder map (server folder -> library folder)
# ---------------------------------------------------------------------------
# Keys are paths relative to /uploads/pdfs/books/ (forward slashes, no leading
# slash). Values are paths relative to library/ (forward slashes, no leading or
# trailing slash). 274 entries, one per leaf source folder.
FOLDER_MAP: Final[dict[str, str]] = {
    'accounting1_boardqa': '04_HSC/HSC_Board_QA/Business_Studies/Accounting_1st_Paper',
    'accounting2_boardqa': '04_HSC/HSC_Board_QA/Business_Studies/Accounting_2nd_Paper',
    'agri1_boardqa': '04_HSC/HSC_Board_QA/Optional/Agriculture_Studies_1st_Paper',
    'agri2_boardqa': '04_HSC/HSC_Board_QA/Optional/Agriculture_Studies_2nd_Paper',
    'bangla1_boardqa': '04_HSC/HSC_Board_QA/Common/Bangla_1st_Paper',
    'bangla1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Common/Bangla_1st_Paper',
    'bangla1st_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/Bangla_1st_Paper/Test_Papers',
    'bangla2_boardqa': '04_HSC/HSC_Board_QA/Common/Bangla_2nd_Paper',
    'bangla2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Common/Bangla_2nd_Paper',
    'bangla2nd_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/Bangla_2nd_Paper/Test_Papers',
    'bangla_scholership': '05_Scholarship/Class_08_Scholarship/Bangla',
    'bebshay1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Business_Studies/Business_Organization_and_Management_1st_Paper',
    'bebshay2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Business_Studies/Business_Organization_and_Management_2nd_Paper',
    'bgs_scholership': '05_Scholarship/Class_08_Scholarship/Bangladesh_and_Global_Studies',
    'bgs_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Science/Bangladesh_and_Global_Studies/Test_Papers',
    'biggan_scholership': '05_Scholarship/Class_08_Scholarship/Science',
    'biology1_boardqa': '04_HSC/HSC_Board_QA/Science/Biology_1st_Paper',
    'biology2_boardqa': '04_HSC/HSC_Board_QA/Science/Biology_2nd_Paper',
    'biology_lecture_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Science/Biology/Lecture_Test_Papers',
    'biology_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Science/Biology/Test_Papers',
    'business1_boardqa': '04_HSC/HSC_Board_QA/Business_Studies/Business_Organization_and_Management_1st_Paper',
    'business2_boardqa': '04_HSC/HSC_Board_QA/Business_Studies/Business_Organization_and_Management_2nd_Paper',
    'chemistry1_boardqa': '04_HSC/HSC_Board_QA/Science/Chemistry_1st_Paper',
    'chemistry2_boardqa': '04_HSC/HSC_Board_QA/Science/Chemistry_2nd_Paper',
    'chemistry_lecture_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Science/Chemistry/Lecture_Test_Papers',
    'chemistry_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Science/Chemistry/Test_Papers',
    'class1/আকাইদওফিকহ': '01_Primary/Class_01/Madrasa_Ibtedayi/Aqaid_and_Fiqh',
    'class1/আদদুরুসুলআরাবিয়্যাহ': '01_Primary/Class_01/Madrasa_Ibtedayi/Ad-durusul_Arabiyyah',
    'class1/ইংরেজী': '01_Primary/Class_01/English',
    'class1/কুরআনমাজিদওতাজভিদ': '01_Primary/Class_01/Madrasa_Ibtedayi/Quran_Majid_and_Tajweed',
    'class1/গণিত': '01_Primary/Class_01/Mathematics',
    'class1/বাংলা': '01_Primary/Class_01/Bangla',
    'class10/math10_suggestion': '02_Secondary/Class_10/Mathematics/Suggestion',
    'class2/englishfortoday(old)': '01_Primary/Class_02/English/English_for_Today_Old',
    'class2/languageandgrammar': '01_Primary/Class_02/English/Language_and_Grammar',
    'class2/আকাইদওফিকহ': '01_Primary/Class_02/Madrasa_Ibtedayi/Aqaid_and_Fiqh',
    'class2/আদদুরুসুলআরাবিয়্যাহ': '01_Primary/Class_02/Madrasa_Ibtedayi/Ad-durusul_Arabiyyah',
    'class2/ইংরেজী': '01_Primary/Class_02/English/English_for_Today',
    'class2/কুরআনমাজিদওতাজভিদ': '01_Primary/Class_02/Madrasa_Ibtedayi/Quran_Majid_and_Tajweed',
    'class2/গণিত': '01_Primary/Class_02/Mathematics',
    'class2/বাংলা': '01_Primary/Class_02/Bangla',
    'class2/বাংলাব্যাকরণ': '01_Primary/Class_02/Bangla/Bangla_Grammar',
    'class3/bangla': '01_Primary/Class_03/Bangla',
    'class3/আকাইদওফিকহ': '01_Primary/Class_03/Madrasa_Ibtedayi/Aqaid_and_Fiqh',
    'class3/আদদুরুসুলআরাবিয়্যাহ': '01_Primary/Class_03/Madrasa_Ibtedayi/Ad-durusul_Arabiyyah',
    'class3/আমারবাংলাবই': '01_Primary/Class_03/Bangla/My_Bangla_Book',
    'class3/ইংরেজী': '01_Primary/Class_03/English/English_for_Today',
    'class3/ইংরেজীগ্রামার': '01_Primary/Class_03/English/Grammar_and_Composition',
    'class3/ইসলামশিক্ষা': '01_Primary/Class_03/Religion_and_Moral_Education/Islam',
    'class3/কুরআনমাজিদওতাজভিদ': '01_Primary/Class_03/Madrasa_Ibtedayi/Quran_Majid_and_Tajweed',
    'class3/খ্রিস্টধর্মওনৈতিকশিক্ষা': '01_Primary/Class_03/Religion_and_Moral_Education/Christian',
    'class3/গণিত': '01_Primary/Class_03/Mathematics',
    'class3/বাংলাদেশওবিশ্বপরিচয়': '01_Primary/Class_03/Bangladesh_and_Global_Studies',
    'class3/বাংলাব্যাকরণ': '01_Primary/Class_03/Bangla/Bangla_Grammar',
    'class3/বিজ্ঞন': '01_Primary/Class_03/Science',
    'class3/বৌদ্ধধর্মওনৈতিকশিক্ষা': '01_Primary/Class_03/Religion_and_Moral_Education/Buddhist',
    'class3/হিন্দুধর্মশিক্ষা': '01_Primary/Class_03/Religion_and_Moral_Education/Hindu',
    'class4/bangla4_panjaree': '01_Primary/Class_04/Bangla/Panjeree',
    'class4/bgs4_panjaree': '01_Primary/Class_04/Bangladesh_and_Global_Studies/Panjeree',
    'class4/buddhist4_panjaree': '01_Primary/Class_04/Religion_and_Moral_Education/Buddhist/Panjeree',
    'class4/english4_panjaree': '01_Primary/Class_04/English/Panjeree',
    'class4/hindu4_panjaree': '01_Primary/Class_04/Religion_and_Moral_Education/Hindu/Panjeree',
    'class4/islam4_panjaree': '01_Primary/Class_04/Religion_and_Moral_Education/Islam/Panjeree',
    'class4/math4_panjaree': '01_Primary/Class_04/Mathematics/Panjeree',
    'class4/science4_panjaree': '01_Primary/Class_04/Science/Panjeree',
    'class5/bangla1st_lecture': '01_Primary/Class_05/Bangla/Lecture',
    'class5/bangla_panjaree': '01_Primary/Class_05/Bangla/Panjeree',
    'class5/bgs_lecture': '01_Primary/Class_05/Bangladesh_and_Global_Studies/Lecture',
    'class5/bgs_panjaree': '01_Primary/Class_05/Bangladesh_and_Global_Studies/Panjeree',
    'class5/buddho5_lecture': '01_Primary/Class_05/Religion_and_Moral_Education/Buddhist/Lecture',
    'class5/cristian5_lecture': '01_Primary/Class_05/Religion_and_Moral_Education/Christian/Lecture',
    'class5/english_lecture': '01_Primary/Class_05/English/Lecture',
    'class5/english_panjaree': '01_Primary/Class_05/English/Panjeree',
    'class5/hindu_lecture': '01_Primary/Class_05/Religion_and_Moral_Education/Hindu/Lecture',
    'class5/hindu_panjaree': '01_Primary/Class_05/Religion_and_Moral_Education/Hindu/Panjeree',
    'class5/islam_lecture': '01_Primary/Class_05/Religion_and_Moral_Education/Islam/Lecture',
    'class5/islam_panjaree': '01_Primary/Class_05/Religion_and_Moral_Education/Islam/Panjeree',
    'class5/math5_panjaree': '01_Primary/Class_05/Mathematics/Panjeree',
    'class5/math_lecture': '01_Primary/Class_05/Mathematics/Lecture',
    'class5/science_lecture': '01_Primary/Class_05/Science/Lecture',
    'class5/science_panjaree': '01_Primary/Class_05/Science/Panjeree',
    'class6/agriculture_newton': '02_Secondary/Class_06/Agriculture_Studies/Newton',
    'class6/agriculture_panjaree': '02_Secondary/Class_06/Agriculture_Studies/Panjeree',
    'class6/bgs_newton': '02_Secondary/Class_06/Bangladesh_and_Global_Studies/Newton',
    'class6/bgs_panjaree': '02_Secondary/Class_06/Bangladesh_and_Global_Studies/Panjeree',
    'class6/english1st_panjaree': '02_Secondary/Class_06/English_1st_Paper/Panjeree',
    'class6/english2nd_lecture': '02_Secondary/Class_06/English_2nd_Paper/Lecture',
    'class6/english2nd_panjaree2': '02_Secondary/Class_06/English_2nd_Paper/Panjeree_2',
    'class6/english2nd_young_learner': '02_Secondary/Class_06/English_2nd_Paper/Young_Learner',
    'class6/english_1st_newton22': '02_Secondary/Class_06/English_1st_Paper/Newton',
    'class6/ict_lecture': '02_Secondary/Class_06/Information_and_Communication_Technology/Lecture',
    'class6/math_panjaree': '02_Secondary/Class_06/Mathematics/Panjeree',
    'class6/physical_newton': '02_Secondary/Class_06/Physical_Education_and_Health/Newton',
    'class6/physical_panjaree2': '02_Secondary/Class_06/Physical_Education_and_Health/Panjeree',
    'class6/science_newton': '02_Secondary/Class_06/Science/Newton',
    'class6/science_panjaree': '02_Secondary/Class_06/Science/Panjeree',
    'class6/গণিত2': '02_Secondary/Class_06/Mathematics/Edition_2',
    'class6/বাংলাদেশওবিশ্বপরিচয়': '02_Secondary/Class_06/Bangladesh_and_Global_Studies',
    'class6/বাংলা১ম(২)2': '02_Secondary/Class_06/Bangla_1st_Paper/Edition_2',
    'class6/বাংলা১ম2': '02_Secondary/Class_06/Bangla_1st_Paper/Edition_1',
    'class7/agriculture7_newton': '02_Secondary/Class_07/Agriculture_Studies/Newton',
    'class7/arts7_newton': '02_Secondary/Class_07/Arts_and_Crafts/Newton',
    'class7/bangla1st7_newton': '02_Secondary/Class_07/Bangla_1st_Paper/Newton',
    'class7/bangla2nd7_bashaniti': '02_Secondary/Class_07/Bangla_2nd_Paper/Bashaniti',
    'class7/bangla2nd7_newton': '02_Secondary/Class_07/Bangla_2nd_Paper/Newton',
    'class7/bgs7_newton': '02_Secondary/Class_07/Bangladesh_and_Global_Studies/Newton',
    'class7/buddu7_newton': '02_Secondary/Class_07/Religion_and_Moral_Education/Buddhist/Newton',
    'class7/domestic7_newton': '02_Secondary/Class_07/Home_Science/Newton',
    'class7/english1st7_newton': '02_Secondary/Class_07/English_1st_Paper/Newton',
    'class7/english2nd7_panjeree': '02_Secondary/Class_07/English_2nd_Paper/Panjeree',
    'class7/hindu7_newton': '02_Secondary/Class_07/Religion_and_Moral_Education/Hindu/Newton',
    'class7/ict7_newton': '02_Secondary/Class_07/Information_and_Communication_Technology/Newton',
    'class7/islam7_newton': '02_Secondary/Class_07/Religion_and_Moral_Education/Islam/Newton',
    'class7/math7_newton': '02_Secondary/Class_07/Mathematics/Newton',
    'class7/math7_panjeree': '02_Secondary/Class_07/Mathematics/Panjeree',
    'class7/physical7_newton': '02_Secondary/Class_07/Physical_Education_and_Health/Newton',
    'class7/science7_newton': '02_Secondary/Class_07/Science/Newton',
    'class7/work7_newton': '02_Secondary/Class_07/Work_and_Life_Oriented_Education/Newton',
    'class7/আকাইদফিকাহ': '02_Secondary/Class_07/Madrasa_Dakhil/Aqaid_and_Fiqh',
    'class7/আললুগাতুলআরাবিয়্যাতুলইত্তিসালিয়্যাহ': '02_Secondary/Class_07/Madrasa_Dakhil/Al-Lughatul_Arabiyyatul_Ittisaliyyah',
    'class7/কুরআনমাজিদওতাজভিদ-২০২৫': '02_Secondary/Class_07/Madrasa_Dakhil/Quran_Majid_and_Tajweed',
    'class8/agriculture8_lecture': '02_Secondary/Class_08/Agriculture_Studies/Lecture',
    'class8/bangla1st8_lecture': '02_Secondary/Class_08/Bangla_1st_Paper/Lecture',
    'class8/bangla1st8_panjeree': '02_Secondary/Class_08/Bangla_1st_Paper/Panjeree',
    'class8/bangla2nd8_byakoron': '02_Secondary/Class_08/Bangla_2nd_Paper/Byakoron',
    'class8/bangla2nd8_lecture': '02_Secondary/Class_08/Bangla_2nd_Paper/Lecture',
    'class8/bangla2nd8_newton': '02_Secondary/Class_08/Bangla_2nd_Paper/Newton',
    'class8/bangla2nd8_panjeree': '02_Secondary/Class_08/Bangla_2nd_Paper/Panjeree',
    'class8/bgs8_lecture': '02_Secondary/Class_08/Bangladesh_and_Global_Studies/Lecture',
    'class8/bgs8_panjeree': '02_Secondary/Class_08/Bangladesh_and_Global_Studies/Panjeree',
    'class8/english1st8_lecture': '02_Secondary/Class_08/English_1st_Paper/Lecture',
    'class8/english1st8_panjeree': '02_Secondary/Class_08/English_1st_Paper/Panjeree',
    'class8/english2nd8_lecture': '02_Secondary/Class_08/English_2nd_Paper/Lecture',
    'class8/english2nd8_panjeree': '02_Secondary/Class_08/English_2nd_Paper/Panjeree',
    'class8/english2nd8_perfection': '02_Secondary/Class_08/English_2nd_Paper/Perfection',
    'class8/ict8_lecture': '02_Secondary/Class_08/Information_and_Communication_Technology/Lecture',
    'class8/ict8_panjeree': '02_Secondary/Class_08/Information_and_Communication_Technology/Panjeree',
    'class8/math8_lecture': '02_Secondary/Class_08/Mathematics/Lecture',
    'class8/math8_panjeree': '02_Secondary/Class_08/Mathematics/Panjeree',
    'class8/physical8_lecture': '02_Secondary/Class_08/Physical_Education_and_Health/Lecture',
    'class8/physical8_panjeree': '02_Secondary/Class_08/Physical_Education_and_Health/Panjeree',
    'class8/science8_lecture': '02_Secondary/Class_08/Science/Lecture',
    'class8/science8_panjeree': '02_Secondary/Class_08/Science/Panjeree',
    'class8/work8_lecture': '02_Secondary/Class_08/Work_and_Life_Oriented_Education/Lecture',
    'class8/work8_panjeree': '02_Secondary/Class_08/Work_and_Life_Oriented_Education/Panjeree',
    'class9/bangla1st9_lecture': '02_Secondary/Class_09/Bangla_1st_Paper/Lecture',
    'class9/bangla1st9_panjaree': '02_Secondary/Class_09/Bangla_1st_Paper/Panjeree',
    'class9/bangla2nd9_beakoron': '02_Secondary/Class_09/Bangla_2nd_Paper/Byakoron',
    'class9/bangla2nd9_panjaree': '02_Secondary/Class_09/Bangla_2nd_Paper/Panjeree',
    'class9/bgs9_newton': '02_Secondary/Class_09/Bangladesh_and_Global_Studies/Newton',
    'class9/bgs9_panjaree': '02_Secondary/Class_09/Bangladesh_and_Global_Studies/Panjeree',
    'class9/biology9_newton': '02_Secondary/Class_09/Biology/Newton',
    'class9/biology9_panjaree': '02_Secondary/Class_09/Biology/Panjeree',
    'class9/buddo9_panjeree': '02_Secondary/Class_09/Religion_and_Moral_Education/Buddhist/Panjeree',
    'class9/chemistry9_newton': '02_Secondary/Class_09/Chemistry/Newton',
    'class9/chemistry9_panjaree': '02_Secondary/Class_09/Chemistry/Panjeree',
    'class9/english1st9_panjaree': '02_Secondary/Class_09/English_1st_Paper/Panjeree',
    'class9/english2nd9@panjaree': '02_Secondary/Class_09/English_2nd_Paper/Panjeree',
    'class9/english2nd9_young_learner': '02_Secondary/Class_09/English_2nd_Paper/Young_Learner',
    'class9/geography9_panjaree': '02_Secondary/Class_09/Geography_and_Environment/Panjeree',
    'class9/highermath9_newton': '02_Secondary/Class_09/Higher_Mathematics/Newton',
    'class9/highermath9_panjaree': '02_Secondary/Class_09/Higher_Mathematics/Panjeree',
    'class9/hindu9_lecture': '02_Secondary/Class_09/Religion_and_Moral_Education/Hindu/Lecture',
    'class9/hindu9_panjaree': '02_Secondary/Class_09/Religion_and_Moral_Education/Hindu/Panjeree',
    'class9/history9_lecture': '02_Secondary/Class_09/History_of_Bangladesh_and_World_Civilization/Lecture',
    'class9/ict9_newton': '02_Secondary/Class_09/Information_and_Communication_Technology/Newton',
    'class9/ict9_panjaree': '02_Secondary/Class_09/Information_and_Communication_Technology/Panjeree',
    'class9/islam9_lecture': '02_Secondary/Class_09/Religion_and_Moral_Education/Islam/Lecture',
    'class9/islam9_panjaree': '02_Secondary/Class_09/Religion_and_Moral_Education/Islam/Panjeree',
    'class9/math9_newton': '02_Secondary/Class_09/Mathematics/Newton',
    'class9/math9_panjaree': '02_Secondary/Class_09/Mathematics/Panjeree',
    'class9/physics9_newton': '02_Secondary/Class_09/Physics/Newton',
    'class9/physics9_panjaree': '02_Secondary/Class_09/Physics/Panjeree',
    'class9/বাংলা১ম': '02_Secondary/Class_09/Bangla_1st_Paper',
    'class9/ভূগোলওপরিবেশ': '02_Secondary/Class_09/Geography_and_Environment',
    'english1_boardqa': '04_HSC/HSC_Board_QA/Common/English_1st_Paper',
    'english1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Common/English_1st_Paper',
    'english1st_lecture_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/English_1st_Paper/Lecture_Test_Papers',
    'english1st_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/English_1st_Paper/Test_Papers',
    'english2_boardqa': '04_HSC/HSC_Board_QA/Common/English_2nd_Paper',
    'english2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Common/English_2nd_Paper',
    'english2nd_lecture_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/English_2nd_Paper/Lecture_Test_Papers',
    'english2nd_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/English_2nd_Paper/Test_Papers',
    'english_scholership': '05_Scholarship/Class_08_Scholarship/English',
    'finance1_boardqa': '04_HSC/HSC_Board_QA/Business_Studies/Finance_Banking_and_Insurance_1st_Paper',
    'finance1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Business_Studies/Finance_Banking_and_Insurance_1st_Paper',
    'finance2_boardqa': '04_HSC/HSC_Board_QA/Business_Studies/Finance_Banking_and_Insurance_2nd_Paper',
    'finance2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Business_Studies/Finance_Banking_and_Insurance_2nd_Paper',
    'gonit_scholership': '05_Scholarship/Class_08_Scholarship/Mathematics',
    'higher_math_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Science/Higher_Mathematics/Test_Papers',
    'hisabbiggan1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Business_Studies/Accounting_1st_Paper',
    'hisabbiggan2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Business_Studies/Accounting_2nd_Paper',
    'history1_boardqa': '04_HSC/HSC_Board_QA/Humanities/History_1st_Paper',
    'history2_boardqa': '04_HSC/HSC_Board_QA/Humanities/History_2nd_Paper',
    'ict_boardqa': '04_HSC/HSC_Board_QA/Common/ICT',
    'ict_hsctextpaper': '04_HSC/HSC_Test_Papers/Common/ICT',
    'ict_lecture_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/ICT/Lecture_Test_Papers',
    'ict_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/ICT/Test_Papers',
    'islam_lecture_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/Religion_and_Moral_Education/Islam/Lecture_Test_Papers',
    'islamedu1_boardqa': '04_HSC/HSC_Board_QA/Humanities/Islamic_Studies_1st_Paper',
    'islamedu2_boardqa': '04_HSC/HSC_Board_QA/Humanities/Islamic_Studies_2nd_Paper',
    'islameritihas1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Humanities/Islamic_History_and_Culture_1st_Paper',
    'islamhistory1_boardqa': '04_HSC/HSC_Board_QA/Humanities/Islamic_History_and_Culture_1st_Paper',
    'islamshikkha1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Humanities/Islamic_Studies_1st_Paper',
    'islamshikkha2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Humanities/Islamic_Studies_2nd_Paper',
    'itihas1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Humanities/History_1st_Paper',
    'itihas2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Humanities/History_2nd_Paper',
    'jibobiggan1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Science/Biology_1st_Paper',
    'jibobiggan2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Science/Biology_2nd_Paper',
    'krishishikkha1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Optional/Agriculture_Studies_1st_Paper',
    'krishishikkha2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Optional/Agriculture_Studies_2nd_Paper',
    'math1_boardqa': '04_HSC/HSC_Board_QA/Science/Higher_Mathematics_1st_Paper',
    'math2_boardqa': '04_HSC/HSC_Board_QA/Science/Higher_Mathematics_2nd_Paper',
    'math_lecture_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/Mathematics/Lecture_Test_Papers',
    'math_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Common/Mathematics/Test_Papers',
    'physics1_boardqa': '04_HSC/HSC_Board_QA/Science/Physics_1st_Paper',
    'physics2_boardqa': '04_HSC/HSC_Board_QA/Science/Physics_2nd_Paper',
    'physics_lecture_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Science/Physics/Lecture_Test_Papers',
    'physics_ssc27_testpaper': '03_SSC/SSC_2027_Test_Papers/Science/Physics/Test_Papers',
    'podartho1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Science/Physics_1st_Paper',
    'podartho2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Science/Physics_2nd_Paper',
    'porisongkhan1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Humanities/Statistics_1st_Paper',
    'porisongkhan2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Humanities/Statistics_2nd_Paper',
    'production1_boardqa': '04_HSC/HSC_Board_QA/Business_Studies/Production_Management_and_Marketing_1st_Paper',
    'production2_boardqa': '04_HSC/HSC_Board_QA/Business_Studies/Production_Management_and_Marketing_2nd_Paper',
    'rosayon1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Science/Chemistry_1st_Paper',
    'rosayon2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Science/Chemistry_2nd_Paper',
    'ssc2026/mathsupplement2026': '03_SSC/SSC_2026/Common/Mathematics/Math_Supplement_2026',
    'ssc2026/ssc500mcq': '03_SSC/SSC_2026/Common/SSC_500_MCQ',
    'ssc2026/ssc_dakhil_scholarship2026': '03_SSC/SSC_2026/Dakhil_Scholarship_Results_2026',
    'ssc2026/sscsupplement2026': '03_SSC/SSC_2026/Common/SSC_Supplement_2026',
    'ssc2026/ইংরেজী১ম': '03_SSC/SSC_2026/Common/English_1st_Paper',
    'ssc2026/ইংরেজী২য়': '03_SSC/SSC_2026/Common/English_2nd_Paper',
    'ssc2026/ইংরেজী২য়(২)': '03_SSC/SSC_2026/Common/English_2nd_Paper/Edition_2',
    'ssc2026/ইসলামশিক্ষা': '03_SSC/SSC_2026/Common/Religion_and_Moral_Education/Islam',
    'ssc2026/উচ্চতরগণিত': '03_SSC/SSC_2026/Science/Higher_Mathematics',
    'ssc2026/গণিত': '03_SSC/SSC_2026/Common/Mathematics',
    'ssc2026/গণিত-মেইডইজিটেস্টপেপার': '03_SSC/SSC_2026/Common/Mathematics/Made_Easy_Test_Paper',
    'ssc2026/জীববিজ্ঞান': '03_SSC/SSC_2026/Science/Biology',
    'ssc2026/তথ্যওযোগাযোগপ্রযুক্তি': '03_SSC/SSC_2026/Common/Information_and_Communication_Technology',
    'ssc2026/পদার্থবিজ্ঞান': '03_SSC/SSC_2026/Science/Physics',
    'ssc2026/বাংলাদেশওবিশ্বপরিচয়': '03_SSC/SSC_2026/Science/Bangladesh_and_Global_Studies',
    'ssc2026/বাংলা১ম': '03_SSC/SSC_2026/Common/Bangla_1st_Paper',
    'ssc2026/বাংলা২য়': '03_SSC/SSC_2026/Common/Bangla_2nd_Paper',
    'ssc2026/রসায়ন': '03_SSC/SSC_2026/Science/Chemistry',
    'sscsupplement2027/accounting_supplement': '03_SSC/SSC_2027_Supplement/Business_Studies/Accounting',
    'sscsupplement2027/agriculture_supplement': '03_SSC/SSC_2027_Supplement/Optional/Agriculture_Studies',
    'sscsupplement2027/bangla1st_supplement': '03_SSC/SSC_2027_Supplement/Common/Bangla_1st_Paper',
    'sscsupplement2027/bangla2nd_supplement': '03_SSC/SSC_2027_Supplement/Common/Bangla_2nd_Paper',
    'sscsupplement2027/bgs_supplement': '03_SSC/SSC_2027_Supplement/Science/Bangladesh_and_Global_Studies',
    'sscsupplement2027/biology_supplement': '03_SSC/SSC_2027_Supplement/Science/Biology',
    'sscsupplement2027/bussiness_supplement': '03_SSC/SSC_2027_Supplement/Business_Studies/Business_Entrepreneurship',
    'sscsupplement2027/chemistry_supplement': '03_SSC/SSC_2027_Supplement/Science/Chemistry',
    'sscsupplement2027/civics_supplement': '03_SSC/SSC_2027_Supplement/Humanities/Civics_and_Citizenship',
    'sscsupplement2027/domestic_supplement': '03_SSC/SSC_2027_Supplement/Optional/Home_Science',
    'sscsupplement2027/economics_supplement': '03_SSC/SSC_2027_Supplement/Humanities/Economics',
    'sscsupplement2027/english1st_supplement': '03_SSC/SSC_2027_Supplement/Common/English_1st_Paper',
    'sscsupplement2027/english2nd_supplement': '03_SSC/SSC_2027_Supplement/Common/English_2nd_Paper',
    'sscsupplement2027/finance_supplement': '03_SSC/SSC_2027_Supplement/Business_Studies/Finance_and_Banking',
    'sscsupplement2027/geography_supplement': '03_SSC/SSC_2027_Supplement/Humanities/Geography_and_Environment',
    'sscsupplement2027/highermath_supplement': '03_SSC/SSC_2027_Supplement/Science/Higher_Mathematics',
    'sscsupplement2027/hindu_supplement': '03_SSC/SSC_2027_Supplement/Common/Religion_and_Moral_Education/Hindu',
    'sscsupplement2027/history_supplement': '03_SSC/SSC_2027_Supplement/Humanities/History_of_Bangladesh_and_World_Civilization',
    'sscsupplement2027/ict_supplement': '03_SSC/SSC_2027_Supplement/Common/Information_and_Communication_Technology',
    'sscsupplement2027/islam_supplement': '03_SSC/SSC_2027_Supplement/Common/Religion_and_Moral_Education/Islam',
    'sscsupplement2027/math_supplement': '03_SSC/SSC_2027_Supplement/Common/Mathematics',
    'sscsupplement2027/physics_supplement': '03_SSC/SSC_2027_Supplement/Science/Physics',
    'sscsupplement2027/science_supplement': '03_SSC/SSC_2027_Supplement/Humanities/General_Science',
    'stats1_boardqa': '04_HSC/HSC_Board_QA/Humanities/Statistics_1st_Paper',
    'stats2_boardqa': '04_HSC/HSC_Board_QA/Humanities/Statistics_2nd_Paper',
    'ucchotorgonit1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Science/Higher_Mathematics_1st_Paper',
    'ucchotorgonit2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Science/Higher_Mathematics_2nd_Paper',
    'utpadon1st_hsctextpaper': '04_HSC/HSC_Test_Papers/Business_Studies/Production_Management_and_Marketing_1st_Paper',
    'utpadon2nd_hsctextpaper': '04_HSC/HSC_Test_Papers/Business_Studies/Production_Management_and_Marketing_2nd_Paper',
}

# The Class 5 scholarship booklet lives in a single source folder but contains
# one PDF per subject, so it is mapped file-by-file instead of folder-by-folder.
CLASS5_SCHOLARSHIP_FILES: Final[dict[str, str]] = {
    "01_bangla.pdf": "Bangla",
    "02_english.pdf": "English",
    "03_gonit.pdf": "Mathematics",
    "04_biggan.pdf": "Science",
    "05_bgs.pdf": "Bangladesh_and_Global_Studies",
    "06_islam_shiksha.pdf": "Religion_and_Moral_Education/Islam",
}


# ---------------------------------------------------------------------------
# 4. Text helpers
# ---------------------------------------------------------------------------

def _sanitize(text: str) -> str:
    """Remove invisible characters and replace Windows-illegal characters.

    >>> _sanitize('  a\\u200bb:c*  ')
    'ab c'
    """
    if not text:
        return ""
    text = ZERO_WIDTH_RE.sub("", text)
    text = INVALID_RE.sub(" ", text)
    text = SPACE_RE.sub(" ", text).strip()
    # A Windows file/folder name may not end with a dot or a space.
    return text.strip(". ")


def clean_title(title: str | None, maxlen: int = MAX_TITLE_LEN) -> str:
    """Return a safe, length-limited title for use in a file name.

    Empty/None titles return ``""`` so callers can fall back to a numbered name.
    """
    cleaned = _sanitize(title or "")
    if len(cleaned) > maxlen:
        cleaned = cleaned[:maxlen].rstrip(" .")
    return cleaned


def clean_filename(basename: str, maxlen: int = MAX_STEM_LEN) -> str:
    """Normalise a PDF basename into a readable, Windows-safe ``*.pdf`` name.

    Steps (in order):
      1. drop the extension, sanitize illegal/invisible characters;
      2. strip trailing timestamp / hash noise;
      3. strip redundant Class/SSC/Paper prefixes;
      4. turn ``__`` into `` - ``, ``_`` into a space, normalise dashes;
      5. collapse whitespace, trim leading/trailing separators;
      6. truncate to *maxlen*, fall back to ``"document"`` if nothing is left.

    The returned name always ends in lower-case ``.pdf``.
    """
    if not basename or not isinstance(basename, str):
        return "document.pdf"

    stem = basename[:-4] if basename.lower().endswith(".pdf") else basename
    stem = _sanitize(stem)
    stem = TS_RE.sub("", stem)

    for rx in PREFIX_RES:
        stem = rx.sub("", stem)

    # ``__`` separates a section from its title in the app's naming scheme.
    stem = re.sub(r"_{2,}", " - ", stem)
    stem = stem.replace("_", " ")
    stem = re.sub(r"\s*-\s*", " - ", stem)
    stem = SPACE_RE.sub(" ", stem).strip(" -._")

    if not stem:
        stem = "document"

    if len(stem) > maxlen:
        stem = stem[:maxlen].rstrip(" -._") or "document"

    return stem + ".pdf"


# ---------------------------------------------------------------------------
# 5. Path parsing and legacy-mirror reconstruction
# ---------------------------------------------------------------------------

def normalize_pdf_path(pdf_path: str) -> str:
    """Canonicalise a catalog PDF path to ``/uploads/pdfs/books/...``.

    * Strips surrounding whitespace and converts backslashes to forward slashes.
    * Rewrites the known ``/uploads/pdfs/bookus/`` typo to ``/uploads/pdfs/books/``.
    * Raises ``ValueError`` for paths outside the books tree.
    """
    if not pdf_path or not isinstance(pdf_path, str):
        raise ValueError(f"pdf_path must be a non-empty string, got {pdf_path!r}")

    path = pdf_path.strip().replace("\\", "/")
    if path.startswith(BOOKUS_PREFIX):
        path = BOOKS_PREFIX + path[len(BOOKUS_PREFIX):]
    if not path.startswith(BOOKS_PREFIX):
        raise ValueError(f"unsupported PDF path (expected {BOOKS_PREFIX}...): {pdf_path!r}")
    return path


def split_pdf_path(pdf_path: str) -> tuple[str, str]:
    """Return ``(folder_key, basename)`` for a catalog PDF path.

    ``folder_key`` is the path relative to ``/uploads/pdfs/books/`` (e.g.
    ``class9/math9_newton`` or ``accounting1_boardqa``). Raises ``ValueError``
    if the path is not a valid books PDF path or has no folder.
    """
    path = normalize_pdf_path(pdf_path)
    relative = path[len(BOOKS_PREFIX):]
    if "/" not in relative:
        raise ValueError(f"PDF path has no folder component: {pdf_path!r}")

    folder, basename = relative.rsplit("/", 1)
    if not folder or not basename or not basename.lower().endswith(".pdf"):
        raise ValueError(f"PDF path has an empty folder or non-PDF basename: {pdf_path!r}")
    return folder, basename


def _legacy_safe_segment(segment: str, maxlen: int = MAX_LEGACY_SEGMENT_LEN) -> str:
    """Reproduce the original downloader's ``safe_seg`` for one path segment.

    The raw mirror that ``organize_library.py`` migrates was created by the
    first downloader version, which replaced illegal characters with ``_`` and
    shortened long segments with ``_<sha1[:8]>``. Keeping this function exactly
    equivalent means a fresh raw mirror can be matched against the catalog.
    """
    segment = INVALID_RE.sub("_", segment).strip().rstrip(". ")
    if not segment:
        segment = "_"
    if segment.split(".")[0].upper() in _WINDOWS_RESERVED:
        segment = "_" + segment
    if len(segment) > maxlen:
        stem, ext = segment.rsplit(".", 1) if "." in segment else (segment, "")
        ext = "." + ext if ext else ""
        keep = maxlen - len(ext) - 9
        segment = stem[:keep] + "_" + hashlib.sha1(segment.encode("utf-8")).hexdigest()[:8] + ext
    return segment


def legacy_mirror_relpath(pdf_path: str) -> str:
    """Return the path (relative to ``pdfs/``) the original downloader wrote.

    Example: ``/uploads/pdfs/books/accounting1_boardqa/acc1.pdf`` becomes
    ``books/accounting1_boardqa/acc1.pdf``. The ``/bookus/`` typo row becomes
    ``bookus/...`` (never present in the raw ``pdfs/books`` tree).
    """
    path = pdf_path.strip().replace("\\", "/")
    if path.startswith("/uploads/pdfs/"):
        relative = path[len("/uploads/pdfs/"):]
    elif path.startswith("uploads/pdfs/"):
        relative = path[len("uploads/pdfs/"):]
    else:
        raise ValueError(f"unsupported PDF path (expected /uploads/pdfs/...): {pdf_path!r}")

    parts = [p for p in relative.split("/") if p not in ("", ".")]
    if not parts:
        raise ValueError(f"empty PDF path: {pdf_path!r}")
    return "/".join(_legacy_safe_segment(p) for p in parts)


# ---------------------------------------------------------------------------
# 6. The mapping function
# ---------------------------------------------------------------------------

def target_relpath(pdf_path: str, title: str = "") -> str:
    """Map a catalog PDF path (and its chapter title) to a library-relative path.

    Rules, in order:
      * ``class5_vritti_shohayika_2026`` -> per-file subject map (exact match).
      * ``*_ssc27_testpaper`` -> ``Questions/`` for ``q_NN.pdf`` and ``Answers/``
        for ``a_NN.pdf``, named ``NN - <title>.pdf``.
      * ``*_boardqa`` -> generic numbered files named ``NN - <title>.pdf``.
      * everything else -> ``<target folder>/<clean filename>``.

    Raises ``KeyError`` if the folder is unmapped, ``ValueError`` for a
    malformed path or an unknown Class 5 booklet file.
    """
    folder, basename = split_pdf_path(pdf_path)

    # --- Special case: Class 5 scholarship booklet (one PDF per subject) -----
    if folder == "class5_vritti_shohayika_2026":
        try:
            subject = CLASS5_SCHOLARSHIP_FILES[basename]
        except KeyError as exc:
            raise ValueError(
                f"unknown Class 5 scholarship file {basename!r}; "
                f"known: {sorted(CLASS5_SCHOLARSHIP_FILES)}"
            ) from exc
        return f"05_Scholarship/Class_05_Scholarship_2026/{subject}/{basename}"

    # --- Regular folder mapping ---------------------------------------------
    try:
        target_dir = FOLDER_MAP[folder]
    except KeyError as exc:
        raise KeyError(f"unmapped source folder: {folder!r} (path: {pdf_path!r})") from exc

    # --- SSC 2027 test papers: split question papers and answer keys ---------
    if folder.endswith("_ssc27_testpaper"):
        match = SSC27_QA_RE.match(basename)
        if match:
            kind = "Questions" if match.group(1).lower() == "q" else "Answers"
            number = int(match.group(2))
            clean = clean_title(title)
            name = f"{number:02d} - {clean}.pdf" if clean else f"{number:02d}.pdf"
            return f"{target_dir}/{kind}/{name}"
        # Non-standard file name inside a test-paper folder: clean it normally.
        return f"{target_dir}/{clean_filename(basename)}"

    # --- HSC Board QA: rename generic numbered files from chapter titles ----
    if folder.endswith("_boardqa"):
        match = GENERIC_RE.match(basename)
        if match:
            number = int(match.group(1))
            clean = clean_title(title)
            name = f"{number:02d} - {clean}.pdf" if clean else f"{number:02d}.pdf"
            return f"{target_dir}/{name}"
        return f"{target_dir}/{clean_filename(basename)}"

    # --- Default -------------------------------------------------------------
    return f"{target_dir}/{clean_filename(basename)}"


# ---------------------------------------------------------------------------
# 7. Invariants and self-test
# ---------------------------------------------------------------------------

def validate_mapping() -> list[str]:
    """Check the static map for invariant violations; return a list of problems.

    An empty list means the map is internally consistent. Used by the self-test
    and safe to call from CI.
    """
    problems: list[str] = []
    seen_targets: dict[str, str] = {}

    for source, target in FOLDER_MAP.items():
        if not isinstance(source, str) or not source:
            problems.append(f"invalid source folder key: {source!r}")
            continue
        if not isinstance(target, str) or not target:
            problems.append(f"empty target for {source!r}")
            continue
        if target.startswith("/") or target.endswith("/") or "\\" in target:
            problems.append(f"malformed target for {source!r}: {target!r}")
        if ".." in target.split("/"):
            problems.append(f"path traversal in target for {source!r}: {target!r}")
        if target.split("/")[0] not in STAGE_PREFIXES:
            problems.append(f"target for {source!r} is outside the allowed stages: {target!r}")
        for part in target.split("/"):
            if INVALID_RE.search(part) or part in ("", ".", ".."):
                problems.append(f"unsafe target segment for {source!r}: {part!r}")
        if target in seen_targets:
            problems.append(f"duplicate target {target!r} from {seen_targets[target]!r} and {source!r}")
        else:
            seen_targets[target] = source

    for basename, subject in CLASS5_SCHOLARSHIP_FILES.items():
        if not basename.lower().endswith(".pdf") or not subject:
            problems.append(f"invalid Class 5 scholarship entry: {basename!r} -> {subject!r}")

    return problems


def _self_test() -> None:
    """Assertions over representative inputs; run with ``python library_map.py``."""
    # clean_filename -----------------------------------------------------------
    assert clean_filename("Class_4-_আমার_বাংলা_বই_-_পাঠ_১__রূপময়_বাংলাদেশ_-_26-06-2026_07.19.53_PM.pdf") == \
        "আমার বাংলা বই - পাঠ ১ - রূপময় বাংলাদেশ.pdf"
    assert clean_filename("Class 8- বাংলা ২য় - অধ্যায় ১_ ভাষা ও যোগাযোগ.pdf") == \
        "বাংলা ২য় - অধ্যায় ১ ভাষা ও যোগাযোগ.pdf"
    assert clean_filename("") == "document.pdf"
    assert clean_filename("___") == "document.pdf"
    assert clean_filename("1st_Paper_-_বোর্ডের_প্রশ্ন.pdf") == "বোর্ডের প্রশ্ন.pdf"

    # split / normalize --------------------------------------------------------
    assert split_pdf_path("/uploads/pdfs/books/accounting1_boardqa/acc1.pdf") == \
        ("accounting1_boardqa", "acc1.pdf")
    assert split_pdf_path("/uploads/pdfs/bookus/class1/x/a.pdf") == ("class1/x", "a.pdf")
    for bad in ("", "/other/path.pdf", "/uploads/pdfs/books/top.pdf", "/uploads/pdfs/books/x/a.txt"):
        try:
            split_pdf_path(bad)
        except ValueError:
            pass
        else:  # pragma: no cover - failure path
            raise AssertionError(f"expected ValueError for {bad!r}")

    # target_relpath -----------------------------------------------------------
    assert target_relpath("/uploads/pdfs/books/accounting1_boardqa/acc1.pdf", "হিসাববিজ্ঞান পরিচিতি") == \
        "04_HSC/HSC_Board_QA/Business_Studies/Accounting_1st_Paper/01 - হিসাববিজ্ঞান পরিচিতি.pdf"
    assert target_relpath(
        "/uploads/pdfs/books/class9/math9_newton/Class_9-_গণিত_-_অধ্যায়_১__বাস্তব_সংখ্যা_-_27-09-2026_05.44.46_PM.pdf",
        "অধ্যায় ১: বাস্তব সংখ্যা",
    ) == "02_Secondary/Class_09/Mathematics/Newton/গণিত - অধ্যায় ১ - বাস্তব সংখ্যা.pdf"
    assert target_relpath("/uploads/pdfs/books/math_ssc27_testpaper/q_01.pdf", "সূচিপত্র ও মানবণ্টন") == \
        "03_SSC/SSC_2027_Test_Papers/Common/Mathematics/Test_Papers/Questions/01 - সূচিপত্র ও মানবণ্টন.pdf"
    assert target_relpath("/uploads/pdfs/books/math_ssc27_testpaper/a_03.pdf", "") == \
        "03_SSC/SSC_2027_Test_Papers/Common/Mathematics/Test_Papers/Answers/03.pdf"
    assert target_relpath("/uploads/pdfs/books/class5_vritti_shohayika_2026/03_gonit.pdf") == \
        "05_Scholarship/Class_05_Scholarship_2026/Mathematics/03_gonit.pdf"

    # legacy mirror ------------------------------------------------------------
    assert legacy_mirror_relpath("/uploads/pdfs/books/accounting1_boardqa/acc1.pdf") == \
        "books/accounting1_boardqa/acc1.pdf"
    assert legacy_mirror_relpath("/uploads/pdfs/bookus/class1/x/a.pdf") == "bookus/class1/x/a.pdf"

    # map invariants -----------------------------------------------------------
    problems = validate_mapping()
    assert not problems, "mapping invariants failed: " + "; ".join(problems[:5])
    assert len(FOLDER_MAP) == 274, f"expected 274 folder entries, got {len(FOLDER_MAP)}"


if __name__ == "__main__":  # pragma: no cover - manual invocation
    _self_test()
    print(f"library_map self-test: OK ({len(FOLDER_MAP)} folders, {len(CLASS5_SCHOLARSHIP_FILES)} scholarship files)")
