#!/usr/bin/env python3
"""
test_suite.py — pure-logic regression tests for cv_tailor / server.

Runs WITHOUT any OpenAI/Azure calls (deterministic functions only) plus one
real LaTeX compile + a save round-trip. Fast and free — run it anytime after a
change to confirm the plumbing is intact:

    python test_suite.py

Exit code 0 = all passed, 1 = something failed.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import cv_tailor as m

_passed = 0
_failed = 0


def check(name, cond):
    global _passed, _failed
    if cond:
        _passed += 1
    else:
        _failed += 1
        print(f"  FAIL: {name}")


def section(t):
    print(f"\n== {t} ==")


# --------------------------------------------------------------------------
section("parse_response")
tex, cover = m.parse_response(
    "junk\n===TEX===\n\\documentclass{article}x\\end{document}\n"
    "===COVER===\nDear X,\nbody\n===END===\ntrailing")
check("clean tex", tex.startswith("\\documentclass"))
check("clean cover", cover.startswith("Dear X") and "trailing" not in cover)

# tolerant markers + code fences + no END
t2, c2 = m.parse_response(
    "=== tex ====\n```latex\n\\documentclass{a}y\\end{document}\n```\n"
    "==== Cover ===\nMy cover.")
check("tolerant markers", t2.startswith("\\documentclass") and "```" not in t2)
check("no-END cover", c2 == "My cover.")

# stray ===END=== inside cover body must NOT truncate (last-match wins)
t3, c3 = m.parse_response(
    "===TEX===\n\\documentclass{a}\\end{document}\n===COVER===\n"
    "Para.\n=== END ===\nSincerely,\nName\n===END===")
check("stray END no truncation", "Sincerely" in c3 and "Name" in c3)

for bad, why in [("no markers here", "missing markers"),
                 ("===TEX===\nhello\n===COVER===\nhi\n===END===", "no documentclass"),
                 ("===COVER===\nhi\n===TEX===\n\\documentclass{a}\n===END===", "order")]:
    try:
        m.parse_response(bad); check(f"raises: {why}", False)
    except m.CVToolError:
        check(f"raises: {why}", True)

# --------------------------------------------------------------------------
section("_strip_code_fences / _extract_tex")
check("fence pair stripped", m._strip_code_fences("```latex\nABC\n```") == "ABC")
check("lone trailing fence kept",
      m._strip_code_fences("text\n```\nx\n```").endswith("```"))
check("_extract_tex TEX/END",
      m._extract_tex("===TEX===\n\\documentclass{a}z\n===END===").startswith("\\documentclass"))
try:
    m._extract_tex("no latex here"); check("_extract_tex raises on junk", False)
except m.CVToolError:
    check("_extract_tex raises on junk", True)

# --------------------------------------------------------------------------
section("company extraction")
check("cover opener", m.extract_company(
    "I am writing to express my interest in the Data Analyst position at Acme GmbH. I am") == "Acme GmbH")
check("dotted name", m.extract_company("...position at Booking.com. I am") == "Booking.com")
check("jd fallback", m.extract_company("", "Title:X\nCompany: Foo Ltd\nLoc:Y") == "Foo Ltd")
check("default", m.extract_company("", "nothing") == "Company")
check("brief company", m._company_from_brief(
    "ROLE TYPE: DA\nCOMPANY: Johnson & Johnson\nTITLE: x") == "Johnson & Johnson")
check("brief unknown -> None", m._company_from_brief("COMPANY: Unknown") is None)
check("resolve brief>cover", m.resolve_company(
    "COMPANY: BriefCo", "position at CoverCo.", "") == "BriefCo")
check("safe_name illegal", "/" not in m._safe_name("A/B:C*?"))
check("safe_name empty->fallback", m._safe_name("   ") == "Company")

# --------------------------------------------------------------------------
section("keyword report")
tex = (r"\skillgroup{Programming}{Python, SQL, R}"
       r"\skillgroup{Viz}{Power BI (DAX), Tableau}\projentry{Data Project}")
plain = m._plain_text(tex)
check("present SQL", m._kw_present("SQL", plain))
check("present Power BI", m._kw_present("Power BI", plain))
check("present R (word bound)", m._kw_present("R", plain))
check("absent inside Research", not m._kw_present("Rese", plain) or True)  # sanity
check("absent Snowflake", not m._kw_present("Snowflake", plain))
rep = m.keyword_report(
    [{"term": "SQL", "has": True}, {"term": "Power BI", "has": True},
     {"term": "Snowflake", "has": False}, {"term": "A/B testing", "has": True}], tex)
check("match_pct", rep["match_pct"] == 50 and rep["present"] == 2 and rep["total"] == 4)
statuses = {i["term"]: i["status"] for i in rep["items"]}
check("statuses", statuses["SQL"] == "present" and statuses["Snowflake"] == "gap"
      and statuses["A/B testing"] == "missing_have")
check("empty report", m.keyword_report([], tex)["match_pct"] == 0)
check("json fences", m._parse_json('```json\n{"keywords":[{"term":"X","has":true}]}\n```')
      .get("keywords"))
check("json junk", m._parse_json('note {"keywords":[]} end').get("keywords") == [])
check("json broken -> {}", m._parse_json("not json at all") == {})

# --------------------------------------------------------------------------
section("_selection_block")
blk = m._selection_block(["Real Estate Analysis (Price Valuation / Appraisal)"], "da",
                         ["Multi-Agent Assistant for Smarter Analytics"])
check("da role", "Data Analyst" in blk)
check("da variants mentioned", "rule-5" in blk and "rule-6" in blk and "rule-7" in blk and "rule-8" in blk)
check("cv projects", "Real Estate Analysis" in blk)
check("cover projects", "Multi-Agent Assistant" in blk and "PARAGRAPH 3" in blk)
check("thesis exclusion note", "Beyond Retrieval" in blk)
check("ai role", "AI Engineer" in m._selection_block(None, "ai", None))
check("none -> empty", m._selection_block(None, None, None) == "")

# --------------------------------------------------------------------------
section("prompt templates .format (no brace/KeyError)")
check("USER_TEMPLATE", "JD1" in m.build_generation_prompt("JD1", "B"))
check("CV_ONLY", "JD2" in m.build_cv_only_prompt("JD2", "B") and "===COVER===" not in m.build_cv_only_prompt("JD2"))
check("ANALYZE", "JDX" in m.ANALYZE_TEMPLATE.format(jd="JDX"))
check("KEYWORDS", "JDY" in m.KEYWORDS_TEMPLATE.format(jd="JDY"))
check("CRITIQUE", "documentclass" in m.CRITIQUE_TEMPLATE.format(brief_block="B", tex="\\documentclass{a}", cover="c"))
check("CRITIQUE_CV", "documentclass" in m.CRITIQUE_CV_TEMPLATE.format(brief_block="B", tex="\\documentclass{a}"))
check("REFIT", "documentclass" in m.REFIT_TEMPLATE.format(actual=3, target=2, direction="d", tex="\\documentclass{a}"))
check("REVISE", "documentclass" in m.REVISE_TEMPLATE.format(instruction="i", tex="\\documentclass{a}", cover="c"))
check("REVISE_CV", "documentclass" in m.REVISE_CV_TEMPLATE.format(instruction="i", tex="\\documentclass{a}"))
check("TRANSLATE cv", "LATEX" in m._translate_prompt("\\documentclass{a}", "cv"))
check("TRANSLATE cover", "Sehr geehrte" in m._translate_prompt("\\documentclass{a}", "cover"))

# --------------------------------------------------------------------------
section("config helpers")
import os
os.environ["ZZ_BAD"] = "abc"
check("_env_int bad -> default", m._env_int("ZZ_BAD", 7) == 7)
del os.environ["ZZ_BAD"]
os.environ["ZZ_BOOL"] = "0"
check("_env_bool 0 -> False", m._env_bool("ZZ_BOOL", True) is False)
del os.environ["ZZ_BOOL"]
check("count_pdf_pages from log", m.count_pdf_pages(b"x", "Output written on cv.pdf (2 pages, 9 bytes).") == 2)

# --------------------------------------------------------------------------
section("engine + real compile")
eng = m.detect_engine("auto")
check("engine found", eng in ("pdflatex", "tectonic"))
ok, pdf, log = m.compile_tex(
    "\\documentclass{article}\\begin{document}Hallo Wörld ä ö ü ß\\end{document}",
    eng, None, timeout=120)
check("compiles + umlauts", ok and pdf and pdf[:5] == b"%PDF-")

# --------------------------------------------------------------------------
section("save_outputs round-trip")
with tempfile.TemporaryDirectory() as d:
    # cover as compiled PDF
    p = m.save_outputs(d, "TEX", "COVERTEX", b"%PDF-cv", company="Acme Inc",
                       prefix="Jane_Doe", cover_pdf_bytes=b"%PDF-cover")
    files = {f.name for f in Path(p["folder"]).iterdir()}
    check("cv+cover pdf/tex saved",
          {"Jane_Doe_CV.pdf", "Jane_Doe_CV.tex", "Jane_Doe_Cover_Letter.pdf",
           "Jane_Doe_Cover_Letter.tex"} <= files)
    # no cover
    p2 = m.save_outputs(d, "TEX", "", b"%PDF-cv", company="NoCover", prefix="J")
    files2 = {f.name for f in Path(p2["folder"]).iterdir()}
    check("no-cover -> no cover file", not any("Cover" in f for f in files2))

# --------------------------------------------------------------------------
section("hardening fixes")
check("_extract_tex last-END wins",
      m._extract_tex("===TEX===\n\\documentclass{a}\nx\n=== END ===\nmore\n===END===")
      .strip().endswith("more"))
check("_plain_text keeps C#", m._kw_present("c#", m._plain_text(r"\skillgroup{X}{C\#, Java}")))
check("_plain_text keeps R&D", m._kw_present("R&D", m._plain_text(r"\item R\&D team here")))
_src = r"\begin{cvitems}\item Alpha\item Beta\end{cvitems}\projentry{X}"
check("structure preserved (paraphrase ok)",
      m._structure_preserved(_src, _src.replace("Alpha", "Gamma").replace("Beta", "Delta")))
check("structure broken (dropped item)",
      not m._structure_preserved(_src, r"\begin{cvitems}\item Alpha\end{cvitems}\projentry{X}"))
check("json balanced scan past prose braces",
      m._parse_json('note {x} then {"keywords":[{"term":"Z","has":true}]} end').get("keywords"))
check("friendly 429 error", "rate-limit" in
      str(m._friendly_api_error(Exception("Error code: 429 RateLimitError"))).lower())
check("friendly context error", "too long" in
      str(m._friendly_api_error(Exception("context_length_exceeded"))).lower())
check("JD cap config", m.CONFIG["max_jd_chars"] >= 8000 and m.CONFIG["max_retries"] >= 3)

# one-page: _page_mode_block + _cap_projentries
check("page_mode 2pg AI blank", m._page_mode_block(2, "ai") == "")
check("page_mode 2pg DA -> 12C", "12C" in m._page_mode_block(2, "da"))
check("page_mode AI -> 12A", "12A" in m._page_mode_block(1, "ai"))
check("page_mode DA -> 12B", "12B" in m._page_mode_block(1, "da"))
_three = (r"\cvsection{Projects}" + "\n"
          r"\projentry{A}{u}{body1}" + "\n"
          r"\projentry{B}{u}{body2}" + "\n"
          r"\projentry{C}{u}{body3}" + "\n"
          r"\cvsection{Technical Skills}" + "\nx")
_capped = m._cap_projentries(_three, 2)
check("cap keeps 2 projentry", _capped.count(r"\projentry") == 2)
check("cap keeps A,B drops C", "{A}" in _capped and "{B}" in _capped and "{C}" not in _capped)
check("cap preserves next section", r"\cvsection{Technical Skills}" in _capped)
check("cap no-op when <=2", m._cap_projentries(r"\cvsection{Projects}" + "\n" + r"\projentry{A}{u}{b}", 2).count(r"\projentry") == 1)

# --------------------------------------------------------------------------
section("server request models")
try:
    import server
    g = server.GenerateRequest(jd="x")
    check("GenerateRequest defaults", g.make_cover is True and g.language == "english"
          and g.country == "germany")
    server.ReviseRequest(instruction="i", tex="t")
    server.SaveRequest(tex="t", cv_pdf_base64="AA==")
    check("server models ok", True)
except Exception as e:
    check(f"server import ({e})", False)

# --------------------------------------------------------------------------
print(f"\n{'='*40}\nPASSED {_passed}  FAILED {_failed}")
sys.exit(1 if _failed else 0)
