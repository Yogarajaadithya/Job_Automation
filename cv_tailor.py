#!/usr/bin/env python3
"""
cv_tailor.py — JD -> Tailored CV (LaTeX/PDF) + Cover Letter.

Pipeline (this script ONLY orchestrates; all CV / cover-letter logic lives in
claude.md, the single source of truth). All model calls use claude.md as the
system message:

  1. Read the job description (JD) from a CLI file argument, or from stdin.
  A. (optional) Analyze the JD into a short tailoring brief — role type,
     keywords, project selection — i.e. claude.md's Section 9 steps 1-3.
  B. Generate the tailored CV (.tex) and cover letter in one call, returned in
     plain-text markers (===TEX=== / ===COVER=== / ===END===).
  C. (optional) Self-critique + revise the draft against claude.md's rules
     (truthfulness, banned words, About-Me length, role-line swap, 65/35).
  D. Compile the .tex to PDF locally (Tectonic preferred, else pdflatex x2),
     after copying the portrait photo next to the .tex. On failure, self-heal:
     send the compiler log back to the model to fix the .tex (capped retries).
  E. (optional) Page-fit loop — if the PDF is not the target page count
     (claude.md's CV is 2 pages), ask the model to adjust and recompile.
  5. Save the .tex, .pdf and cover .txt into outputs/ with a timestamp.

Steps A, C and E are toggleable accuracy passes (each is one extra model call).

Configuration lives in CONFIG below and can be overridden by environment
variables (or a .env file) and by CLI flags. Never hardcode the API key — it is
read from the OPENAI_API_KEY environment variable.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# Load a local .env file if python-dotenv is installed (optional convenience).
try:
    from dotenv import load_dotenv  # type: ignore

    load_dotenv()
except Exception:  # pragma: no cover - dotenv is optional
    pass


# ---------------------------------------------------------------------------
# Configuration — one obvious place. Override via environment / .env / CLI.
# ---------------------------------------------------------------------------
def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_int(name: str, default: int) -> int:
    """Like _env but returns an int; on a bad value, warn and use the default
    (never crash at import — keeps misconfiguration friendly for CLI & server)."""
    raw = _env(name, str(default))
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        print(f"WARNING: environment variable {name}={raw!r} is not a valid "
              f"integer; using default {default}.", file=sys.stderr)
        return int(default)


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name, "1" if default else "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


CONFIG = {
    # Provider: "auto" (use Azure if AZURE_OPENAI_* is set, else OpenAI),
    # "openai", or "azure" (env: CV_PROVIDER).
    "provider": _env("CV_PROVIDER", "auto"),
    # Model id (OpenAI) or deployment name (Azure). Placeholder "gpt-5.4".
    # (env: CV_MODEL; falls back to AZURE_OPENAI_DEPLOYMENT_NAME; or --model).
    "model": _env("CV_MODEL", _env("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-5.4")),
    # API surface: "chat" (chat.completions) or "responses" (Responses API).
    # Easy to switch (env: CV_API_MODE, or --api-mode).
    "api_mode": _env("CV_API_MODE", "chat"),
    # LaTeX engine: "auto", "tectonic", or "pdflatex" (env: CV_LATEX_ENGINE,
    # or --engine).
    "engine": _env("CV_LATEX_ENGINE", "auto"),
    # Max output tokens for the generation call (env: CV_MAX_TOKENS).
    "max_tokens": _env_int("CV_MAX_TOKENS", 16000),
    # Per-pass LaTeX compile timeout in seconds (env: CV_COMPILE_TIMEOUT).
    "compile_timeout": _env_int("CV_COMPILE_TIMEOUT", 180),
    # Per-request model timeout (s) and SDK retries — so a throttled deployment
    # fails with a clear error instead of hanging (env: CV_REQUEST_TIMEOUT).
    "request_timeout": _env_int("CV_REQUEST_TIMEOUT", 180),
    "max_retries": _env_int("CV_MAX_RETRIES", 5),
    # Max JD characters sent to the model (guards against giant pastes /
    # context-length errors; env: CV_MAX_JD_CHARS).
    "max_jd_chars": _env_int("CV_MAX_JD_CHARS", 16000),
    # Path to the skill / instruction file = the single source of truth.
    "claude_md": _env("CV_CLAUDE_MD", "claude.md"),
    # Portrait photo referenced by the LaTeX template (copied next to the .tex).
    "photo": _env("CV_PHOTO", "DSC_9502 copy1.jpg"),
    # Base folder for results. Each run is saved under
    # <output_dir>/<month>/<Company>/  (e.g. applications/july/Acme Inc/).
    "output_dir": _env("CV_OUTPUT_DIR", "applications"),
    # Filename prefix for the saved CV / cover letter (good for uploads).
    "file_prefix": _env("CV_FILE_PREFIX", "Yogaraja_Adithya_Somasundar"),
    # Self-healing compile: number of LLM fix-and-recompile retries.
    "self_heal_retries": _env_int("CV_SELF_HEAL_RETRIES", 2),
    # --- Accuracy passes (each is one extra model call; toggle off to save
    #     tokens/time). All on by default. ---
    # Step A: extract a JD tailoring brief (role type, keywords, project picks)
    # before generating (env: CV_ANALYZE_JD).
    "analyze_jd": _env_bool("CV_ANALYZE_JD", True),
    # Step C: self-critique + revise the draft against claude.md's rules —
    # truthfulness, banned words, About-Me length, role-line swap, project rules
    # (env: CV_SELF_CRITIQUE).
    "self_critique": _env_bool("CV_SELF_CRITIQUE", True),
    # Step E: target CV page count (claude.md's CV is 2 pages). 0 disables the
    # page-fit loop (env: CV_TARGET_PAGES).
    "target_pages": _env_int("CV_TARGET_PAGES", 2),
    # Max LLM adjust-and-recompile rounds to reach the target page count
    # (env: CV_PAGE_FIT_RETRIES).
    "page_fit_retries": _env_int("CV_PAGE_FIT_RETRIES", 3),
    # Deterministically refit the About-Me to 64-66 words if it lands outside
    # that band (env: CV_ABOUTME_WORDFIT).
    "aboutme_wordfit": _env_bool("CV_ABOUTME_WORDFIT", True),
    # Azure OpenAI settings (only used when provider resolves to "azure").
    "azure_endpoint": _env("AZURE_OPENAI_API_BASE", _env("AZURE_OPENAI_ENDPOINT", "")),
    "azure_api_version": _env("AZURE_OPENAI_API_VERSION", "2025-01-01-preview"),
}


class CVToolError(Exception):
    """A user-facing error with a friendly, actionable message."""


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------
USER_TEMPLATE = """You are given a job description (JD) below.

Using the full instructions in your system prompt — the candidate's master CV
(LaTeX), the per-JD tailoring rules, the cover-letter format, the About-Me
format and the anti-AI-writing rules — produce BOTH of the following, tailored
to THIS specific JD:

  1. A tailored, FULLY COMPILABLE LaTeX CV document (Section 12/13). It must be a
     complete document (from \\documentclass to \\end{{document}}) that compiles.
  2. A tailored, FULLY COMPILABLE LaTeX cover letter document, built from your
     Section 14 cover-letter template — fill the five body paragraphs per
     Section 5, swap the role line, and use the right LinkedIn for the role. It
     must also be a complete \\documentclass ... \\end{{document}} that compiles.

Tailor the Technical Skills and Projects to the JD's keywords, and swap the
About-Me and the header role line to match the target role, exactly as the
system instructions require. For AI Engineer / AI roles, keep the ENTIRE
Professional Experience section (Freelance Automation & AI Engineer + Data
Science Intern @ TechCiti) EXACTLY as in the Section 12 master — never reword,
retitle, reorder, or drop either entry. For Data Analyst / data-analytics roles,
build the experience per Section 13 rule 8 (Data Science Intern @ TechCiti, then
the FIXED ARAI entry; do NOT include the Freelance entry, and do NOT add any
Research Assistant entry); only the TechCiti bullets may be lightly reworded to
surface the JD's keywords, and the ARAI entry stays verbatim.
{brief}
Return ONLY the two artifacts, wrapped in these EXACT plain-text markers and
nothing else — no commentary, no explanations, no markdown code fences:

===TEX===
<full compilable CV LaTeX document here>
===COVER===
<full compilable cover-letter LaTeX document here>
===END===

JOB DESCRIPTION:
--------------------------------------------------------------------------------
{jd}
"""


def _brief_block(brief: str) -> str:
    if brief and brief.strip():
        return (
            "\nUSE THIS TAILORING BRIEF (derived from the JD per your Section 9 "
            "workflow). It tells you the role type, the exact keywords to "
            "surface, and which projects to select and in what order. Do NOT "
            "treat any skill it marks '(gap)' as one the candidate has:\n"
            + "-" * 80 + "\n" + brief.strip() + "\n" + "-" * 80 + "\n"
        )
    return ""


def build_generation_prompt(jd: str, brief: str = "") -> str:
    """Generation user-message for CV + cover letter, optionally with a brief."""
    return USER_TEMPLATE.format(brief=_brief_block(brief), jd=jd)


CV_ONLY_TEMPLATE = """You are given a job description (JD) below.

Using the full instructions in your system prompt — the candidate's master CV
(LaTeX), the per-JD CV tailoring rules (Section 13), the About-Me format and the
anti-AI-writing rules — produce a tailored, FULLY COMPILABLE LaTeX CV document
for THIS JD. Tailor the Technical Skills and Projects to the JD's keywords, and
swap the About-Me and the header role line to the target role. Do NOT write a
cover letter. For AI Engineer / AI roles, keep the ENTIRE Professional Experience
section (Freelance Automation & AI Engineer + Data Science Intern @ TechCiti)
EXACTLY as in the Section 12 master — never reword, retitle, reorder, or drop
either entry. For Data Analyst / data-analytics roles, build the experience per
Section 13 rule 8 (Data Science Intern @ TechCiti, then the FIXED ARAI entry; do
NOT include the Freelance entry, and do NOT add any Research Assistant entry);
only the TechCiti bullets may be lightly reworded to surface the JD's keywords,
and the ARAI entry stays verbatim.
{brief}
Return ONLY the LaTeX document between these EXACT markers, nothing else (no
commentary, no explanations, no markdown code fences):

===TEX===
<full compilable LaTeX document here>
===END===

JOB DESCRIPTION:
--------------------------------------------------------------------------------
{jd}
"""


def build_cv_only_prompt(jd: str, brief: str = "") -> str:
    """Generation user-message for the CV only (no cover letter)."""
    return CV_ONLY_TEMPLATE.format(brief=_brief_block(brief), jd=jd)


def _selection_block(projects: list[str] | None, role_hint: str | None,
                     cover_projects: list[str] | None = None) -> str:
    """Build a high-priority override block from the user's role + project picks."""
    parts: list[str] = []
    roles = {"ai": "AI Engineer", "da": "Data Analyst"}
    if role_hint in roles:
        r = roles[role_hint]
        extra = (" and the Section 13 Data-role variants: rule-5 Data-Analyst header, "
                 "rule-6 Data-Analyst Technical Skills (Visualization Tools, "
                 "Statistical & Analytical Methods, etc. — NOT the AI categories), "
                 "rule-7 Certifications (Google Data Analytics instead of IBM "
                 "Generative AI Engineering), and rule-8 (add the FIXED Customer & "
                 "Business Analytics Intern @ ARAI experience entry VERBATIM, after "
                 "the TechCiti entry; order: TechCiti, then ARAI — do NOT include the "
                 "AI-role Freelance entry, do NOT add any Research Assistant entry, "
                 "and never reword or change the ARAI numbers). "
                 "Also NEVER include the Beyond Retrieval thesis (Project A) in the "
                 "CV projects or cover-letter Para 3 for this role"
                 if role_hint == "da" else "")
        parts.append(f"TARGET ROLE FAMILY: {r}. Use the {r} About-Me opener{extra}.")
    if projects:
        lines = "\n".join(f"  {i + 1}. {p}" for i, p in enumerate(projects))
        parts.append(
            "CV PROJECTS TO USE (this OVERRIDES your default selection): in the CV "
            "Projects section include EXACTLY these projects, in EXACTLY this order "
            "(most important first), and NO others. Match each to its entry in your "
            "Section 3 project library and keep the normal bullet style and keyword "
            "tailoring:\n" + lines)
    if cover_projects:
        clines = "\n".join(f"  {i + 1}. {p}" for i, p in enumerate(cover_projects))
        parts.append(
            "COVER LETTER PARAGRAPH 3 PROJECTS (override): in the cover letter's "
            "Paragraph 3 feature EXACTLY these project(s), in this order — the first "
            "gets the most space (about 65%) and the second about 35%. Keep the "
            "Section 5 Para 3 narrative style and the fixed opener 'The work closest "
            "to what [company] is building is my ...':\n" + clines)
    if not parts:
        return ""
    return ("\n\n============== USER OVERRIDES (highest priority) =============="
            "\n" + "\n\n".join(parts) + "\n")


def _page_mode_block(target_pages: int | None, role_hint: str | None) -> str:
    """High-priority directive selecting the one-page template when requested.

    One-page: AI roles use Section 12A, data roles use Section 12B (change only
    Skills + Projects; About Me fixed). Two-page: data roles use the self-contained
    Section 12C template; AI roles use the Section 12 master (no directive needed).
    """
    if target_pages == 2:
        if role_hint == "da":
            return (
                "\n\n============== PAGE MODE (highest priority) =============="
                "\nTWO-PAGE MODE (DATA): build the CV from the Section 12C TWO-PAGE "
                "DATA template (self-contained). Do NOT derive it from the Section "
                "12 AI master and do NOT re-apply the rule 5-8 swaps — the "
                "Data-Analyst header, skills, certifications and the TechCiti + ARAI "
                "experience are already in 12C. Tailor ONLY (1) the About Me "
                "(Section 6 Data-Analyst opener, 64-66 words), (2) the Projects "
                "(select, order and keyword-tailor; keep EXACTLY FOUR data projects "
                "and NEVER the Beyond Retrieval thesis) and (3) the Technical Skills "
                "items. Keep the \\newpage after the first project, and keep the "
                "header, Professional Experience (ARAI verbatim), Education and "
                "Certifications byte-for-byte. It MUST stay exactly two pages; if it "
                "runs long, tighten bullet wording rather than dropping a project.\n")
        return ""
    if target_pages != 1:
        return ""
    if role_hint == "da":
        tmpl = "the Section 12B ONE-PAGE DATA template"
        fixed = ("the Data-Analyst header (no Portfolio, the DA LinkedIn, Date of "
                 "Birth, role line 'Data Analyst'), and the Professional Experience "
                 "(Data Science Intern @ TechCiti + the FIXED ARAI entry, both kept "
                 "as in the template; never the Beyond Retrieval thesis in Projects)")
    else:
        tmpl = "the Section 12A ONE-PAGE template"
        fixed = ("the header (role line included) and the Freelance-only "
                 "Professional Experience entry (do NOT add TechCiti or any second "
                 "experience entry)")
    body = (
        f"ONE-PAGE MODE: build the CV from {tmpl} (NOT the Section 12 two-page "
        "master). Keep its macros exactly (one-argument \\certentry, inline "
        "\\skillgroup, and NO \\newpage). This OVERRIDES the earlier instruction "
        "to swap the About Me or the header role line: in one-page mode you CHANGE "
        "ONLY (1) the Technical Skills items (reorder / surface the JD's keywords) "
        "and (2) the Projects (select, order, keyword-tailor the bullets). "
        f"Everything else stays byte-for-byte: {fixed}, Education, Certifications, "
        "and the About Me. The About Me is FIXED from the template and must never "
        "exceed 3 lines — do NOT rewrite or lengthen it. PROJECTS: include EXACTLY "
        "TWO \\projentry blocks and NEVER a third. Keep the bullets concise like "
        "the template; ONLY if the page would otherwise have clear empty space at "
        "the bottom, expand the two projects a little with additional genuine, "
        "JD-relevant detail from their Section 3 library entries (including the "
        "'Verified (code audit)' facts) — never invent anything, and never add a "
        "third project. The result MUST stay on exactly ONE page, so do not "
        "over-expand.")
    return ("\n\n============== PAGE MODE (highest priority) =============="
            "\n" + body + "\n")


def _cap_projentries(tex: str, n: int = 2) -> str:
    """Keep only the first `n` \\projentry blocks in the Projects section.

    One-page mode must hold exactly two projects; the model sometimes adds a
    third that risks overflow. Splitting on the literal token \\projentry is safe
    because it only appears at the start of a project entry.
    """
    marker = "\\cvsection{Projects}"
    start = tex.find(marker)
    if start == -1:
        return tex
    nxt = tex.find("\\cvsection", start + len(marker))  # next section = section end
    end = nxt if nxt != -1 else len(tex)
    section = tex[start:end]
    pieces = section.split("\\projentry")
    if len(pieces) <= n + 1:  # header + up to n projects already
        return tex
    kept = pieces[0] + "".join("\\projentry" + p for p in pieces[1:n + 1])
    if not kept.endswith("\n"):
        kept += "\n"
    return tex[:start] + kept + tex[end:]


# ---------------------------------------------------------------------------
# Keyword / ATS-match report
# ---------------------------------------------------------------------------
KEYWORDS_TEMPLATE = """From the job description below, list the most important hard-skill keywords an ATS would screen for: tools, technologies, languages, frameworks, methods, and key domain terms. Pick the 12-18 most important ones.

For each, decide whether the candidate GENUINELY has it, based on the master CV in your system prompt (Sections 1-3 and the project stacks).

Return ONLY a JSON object, no other text and no code fences, in EXACTLY this shape:
{{"keywords": [{{"term": "SQL", "has": true}}, {{"term": "Snowflake", "has": false}}]}}

Rules: each 'term' uses the JD's own wording, kept short (1-4 words); 'has' is true only if the candidate can genuinely back it up; no duplicates; no commentary.

JOB DESCRIPTION:
--------------------------------------------------------------------------------
{jd}
"""


def _json_candidates(text: str):
    """Yield progressively-scoped candidate JSON substrings from a noisy reply."""
    yield text
    s, e = text.find("{"), text.rfind("}")
    if s != -1 and e > s:
        yield text[s:e + 1]
    depth, start = 0, -1                       # every top-level balanced {...}
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start != -1:
                yield text[start:i + 1]


def _parse_json(text: str) -> dict:
    text = _strip_code_fences(text or "").strip()
    for cand in _json_candidates(text):
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return {}


def _plain_text(tex: str) -> str:
    """Rough LaTeX -> plain lowercase text for keyword presence checks.
    Keeps # & _ % + . - so tokens like C#, R&D, .NET survive; only structural
    LaTeX specials are dropped."""
    t = re.sub(r"\\[a-zA-Z]+\*?", " ", tex or "")   # drop \commands
    for esc, ch in (("\\#", "#"), ("\\&", "&"), ("\\_", "_"),
                    ("\\%", "%"), ("\\$", "$")):     # unescape LaTeX specials
        t = t.replace(esc, ch)
    t = re.sub(r"[{}$~^\\]", " ", t)                # drop only structural specials
    return re.sub(r"\s+", " ", t).lower()


def _kw_present(term: str, plain_lower: str) -> bool:
    t = (term or "").strip().lower()
    if not t:
        return False
    pat = r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])"
    return re.search(pat, plain_lower) is not None


def extract_keywords(client, system: str, jd: str, cfg: dict) -> list[dict]:
    """Ask the model for the JD's key ATS terms + whether the candidate has each."""
    reply = call_model(
        client, system, KEYWORDS_TEMPLATE.format(jd=(jd or "")[:8000]),
        model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"])
    data = _parse_json(reply)
    out, seen = [], set()
    for k in (data.get("keywords") or []):
        term = str(k.get("term", "")).strip()
        if term and term.lower() not in seen:
            seen.add(term.lower())
            out.append({"term": term, "has": bool(k.get("has"))})
    return out


def keyword_report(keywords: list[dict], cv_tex: str) -> dict:
    """Deterministically check which JD keywords appear in the CV; build stats."""
    plain = _plain_text(cv_tex)
    items, present = [], 0
    for k in keywords or []:
        term, has = k.get("term", ""), bool(k.get("has"))
        in_cv = _kw_present(term, plain)
        if in_cv:
            present += 1
        status = "present" if in_cv else ("missing_have" if has else "gap")
        items.append({"term": term, "has": has, "in_cv": in_cv, "status": status})
    total = len(items)
    return {"match_pct": round(100 * present / total) if total else 0,
            "present": present, "total": total, "items": items}


# ---------------------------------------------------------------------------
# German translation pass (translate the finished LaTeX; keep structure/names)
# ---------------------------------------------------------------------------
TRANSLATE_SYSTEM = (
    "You are a professional German translator for career documents (CVs / "
    "Lebenslauf and cover letters / Anschreiben). You translate into natural, "
    "formal German for the German job market, using the polite Sie-form, while "
    "preserving the LaTeX structure exactly."
)


def _translate_prompt(tex: str, kind: str) -> str:
    common = (
        "Translate the human-readable text in the LaTeX document below into "
        "professional German. STRICT rules:\n"
        "- Keep EVERY LaTeX command, macro, environment, brace and option exactly "
        "as-is (\\documentclass, \\usepackage, \\cvsection{...}, \\expentry, "
        "\\projentry, \\skillgroup, \\certentry, minipage, \\item, \\textbf, "
        "\\href, \\vspace, \\newpage, etc.). Only translate the readable words.\n"
        "- Do NOT translate or alter: the candidate's name, company/employer names, "
        "university names, tool/technology/product names (Python, SQL, Power BI, "
        "Tableau, LangChain, XGBoost, FastAPI, Azure, AWS, Neo4j, Qdrant, Pandas, "
        "etc.), certification names, project titles, GitHub links, URLs, email, "
        "phone, LinkedIn, and all numbers, metrics and dates.\n"
        "- Output valid LaTeX that still compiles with pdflatex (UTF-8 umlauts "
        "ä ö ü ß are fine to use directly).\n"
    )
    if kind == "cover":
        specific = (
            "- This is a cover letter (Anschreiben). Translate 'Dear Hiring Team,' "
            "to 'Sehr geehrte Damen und Herren,' and 'Best regards,' to 'Mit "
            "freundlichen Grüßen,'. Translate the language line to exactly 'Ich "
            "verfüge über sehr gute Englischkenntnisse (C1) und gute "
            "Deutschkenntnisse (B1).' Keep it formal, concise and natural.\n"
        )
    else:
        specific = (
            "- Translate the section headings: About Me -> Profil, Professional "
            "Experience -> Berufserfahrung, Education -> Ausbildung, Projects -> "
            "Projekte, Technical Skills -> Technische Kenntnisse, Certifications -> "
            "Zertifikate. Translate the About-Me text and all experience/project "
            "bullet prose into natural German (keep tool names in English inside "
            "the sentences). Keep the header subtitle role and 'M.Sc. Data Science'.\n"
        )
    return (common + specific +
            "\nReturn ONLY the full translated LaTeX between these markers, nothing "
            "else:\n===TEX===\n<translated LaTeX>\n===END===\n\n"
            "==================== LATEX ====================\n" + tex)


_STRUCT_TOKENS = ("\\item", "\\expentry", "\\projentry", "\\skillgroup",
                  "\\certentry", "\\begin{minipage}", "\\end{minipage}", "\\href",
                  "\\begin{cvitems}", "\\end{cvitems}", "\\newpage", "\\cvsection")


def _structure_preserved(src: str, out: str) -> bool:
    """True iff both LaTeX docs have identical counts of structural commands, so a
    translation cannot silently drop a bullet, section, entry or link."""
    return all(src.count(t) == out.count(t) for t in _STRUCT_TOKENS)


def translate_latex(client, tex: str, kind: str, cfg: dict,
                    attempts: int = 2) -> str:
    """Translate a CV/cover LaTeX document into German, preserving structure.
    Retries; raises CVToolError if the LaTeX skeleton was altered (so the caller
    keeps the English version rather than shipping a corrupted German one)."""
    last: CVToolError | None = None
    for _ in range(max(1, attempts)):
        reply = call_model(
            client, TRANSLATE_SYSTEM, _translate_prompt(tex, kind),
            model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"])
        try:
            out = _extract_tex(reply)
        except CVToolError as exc:
            last = exc
            continue
        if _structure_preserved(tex, out):
            return out
        last = CVToolError("German translation changed the LaTeX structure "
                           "(dropped/added a section, bullet or link).")
    raise last or CVToolError("German translation failed.")


# ---------------------------------------------------------------------------
# Step 1 — read the JD
# ---------------------------------------------------------------------------
def read_jd(path_arg: str | None, info=lambda _m: None) -> str:
    """Read the JD from a file path, or from stdin (piped or pasted)."""
    if path_arg:
        path = Path(path_arg)
        if not path.is_file():
            raise CVToolError(f"Job-description file not found: '{path}'.")
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            raise CVToolError(f"Job-description file is empty: '{path}'.")
        return text

    if sys.stdin is None:
        raise CVToolError("No JD file given and no stdin available.")
    if sys.stdin.isatty():
        info(
            "Paste the job description below. When finished, press "
            "Ctrl+Z then Enter (Windows) or Ctrl+D (macOS/Linux):"
        )
    text = sys.stdin.read()
    if not text.strip():
        raise CVToolError("No job description received on stdin.")
    return text


# ---------------------------------------------------------------------------
# Step 2 — call the LLM (switchable between chat.completions and Responses API)
# ---------------------------------------------------------------------------
def resolve_provider(cfg: dict) -> str:
    """Decide whether to use Azure OpenAI or standard OpenAI."""
    provider = (cfg.get("provider") or "auto").lower()
    if provider in ("openai", "azure"):
        return provider
    if provider != "auto":
        raise CVToolError(
            f"Unknown provider '{provider}' (use auto | openai | azure)."
        )
    # Auto: prefer Azure if its key + endpoint are present.
    endpoint = cfg.get("azure_endpoint") or os.environ.get("AZURE_OPENAI_API_BASE") \
        or os.environ.get("AZURE_OPENAI_ENDPOINT")
    if os.environ.get("AZURE_OPENAI_API_KEY") and endpoint:
        return "azure"
    return "openai"


def get_client(cfg: dict):
    """Create an OpenAI or Azure OpenAI client; friendly errors if misconfigured."""
    provider = resolve_provider(cfg)
    try:
        if provider == "azure":
            from openai import AzureOpenAI  # type: ignore
        else:
            from openai import OpenAI  # type: ignore
    except ImportError as exc:
        raise CVToolError(
            "The 'openai' package is not installed (or too old for Azure). Run:\n"
            "  pip install -r requirements.txt"
        ) from exc

    if provider == "azure":
        api_key = os.environ.get("AZURE_OPENAI_API_KEY")
        endpoint = cfg.get("azure_endpoint") or os.environ.get("AZURE_OPENAI_API_BASE") \
            or os.environ.get("AZURE_OPENAI_ENDPOINT")
        api_version = cfg.get("azure_api_version") \
            or os.environ.get("AZURE_OPENAI_API_VERSION")
        if not api_key:
            raise CVToolError(
                "AZURE_OPENAI_API_KEY is not set. Put your Azure OpenAI settings "
                "in a .env file (AZURE_OPENAI_API_KEY, AZURE_OPENAI_API_BASE, "
                "AZURE_OPENAI_API_VERSION, AZURE_OPENAI_DEPLOYMENT_NAME)."
            )
        if not endpoint:
            raise CVToolError(
                "AZURE_OPENAI_API_BASE (the endpoint URL, e.g. "
                "https://<resource>.openai.azure.com/) is not set."
            )
        return AzureOpenAI(
            api_key=api_key, azure_endpoint=endpoint, api_version=api_version,
            timeout=cfg.get("request_timeout") or 180,
            max_retries=cfg.get("max_retries", 2),
        )

    if not os.environ.get("OPENAI_API_KEY"):
        raise CVToolError(
            "OPENAI_API_KEY is not set. Set it first, e.g.:\n"
            "  PowerShell:  $env:OPENAI_API_KEY = 'sk-...'\n"
            "  bash/zsh:    export OPENAI_API_KEY=sk-...\n"
            "(or put it in a .env file next to this script).\n"
            "For Azure OpenAI, set the AZURE_OPENAI_* variables instead."
        )
    return OpenAI(
        timeout=cfg.get("request_timeout") or 180,
        max_retries=cfg.get("max_retries", 2),
    )


def _friendly_api_error(exc: Exception) -> CVToolError:
    """Map an OpenAI/Azure SDK exception to a clear, user-facing CVToolError."""
    name = type(exc).__name__.lower()
    s = str(exc)
    low = s.lower()
    if "ratelimit" in name or "429" in s or "rate limit" in low:
        return CVToolError("Azure is rate-limiting the deployment (too many requests "
                           "in a short time). Wait ~30-60 seconds and try again.")
    if "context_length" in low or "maximum context" in low or "too many tokens" in low:
        return CVToolError("The job description is too long for the model. Shorten it and retry.")
    if "timeout" in name or "timed out" in low:
        return CVToolError("The model request timed out (Azure slow or throttled). Try again.")
    if "authentication" in name or "401" in s or "invalid_api_key" in low:
        return CVToolError("Azure authentication failed. Check AZURE_OPENAI_API_KEY, "
                           "endpoint and api-version in your .env.")
    return CVToolError(f"Model call failed ({type(exc).__name__}): {s[:300]}")


def call_model(client, system: str, user: str, *, model: str, api_mode: str,
               max_tokens: int) -> str:
    """Single model call. Dispatches on api_mode. Returns the raw text reply."""
    api_mode = (api_mode or "chat").lower()
    try:
        if api_mode == "responses":
            return _call_responses(client, system, user, model=model,
                                   max_tokens=max_tokens)
        if api_mode == "chat":
            return _call_chat(client, system, user, model=model,
                              max_tokens=max_tokens)
    except CVToolError:
        raise
    except Exception as exc:
        raise _friendly_api_error(exc) from exc
    raise CVToolError(f"Unknown api_mode '{api_mode}' (use 'chat' or 'responses').")


def _call_chat(client, system: str, user: str, *, model: str,
               max_tokens: int) -> str:
    """chat.completions path. Prefers max_completion_tokens; no temperature."""
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    try:
        resp = client.chat.completions.create(
            model=model, messages=messages, max_completion_tokens=max_tokens,
        )
    except TypeError:
        # Older SDK without the max_completion_tokens kwarg.
        resp = client.chat.completions.create(
            model=model, messages=messages, max_tokens=max_tokens,
        )
    except Exception as exc:  # e.g. server rejects max_completion_tokens
        if "max_completion_tokens" in str(exc) or "max_tokens" in str(exc):
            resp = client.chat.completions.create(
                model=model, messages=messages, max_tokens=max_tokens,
            )
        else:
            raise
    choice = resp.choices[0]
    content = getattr(choice.message, "content", None)
    if not content:
        finish = getattr(choice, "finish_reason", "?")
        raise CVToolError(
            f"The model returned no text (finish_reason={finish}). If this is a "
            "reasoning model, raise CV_MAX_TOKENS / --max-tokens."
        )
    return content


def _call_responses(client, system: str, user: str, *, model: str,
                    max_tokens: int) -> str:
    """Responses API path. system -> instructions, JD -> input."""
    resp = client.responses.create(
        model=model,
        instructions=system,
        input=user,
        max_output_tokens=max_tokens,
    )
    text = getattr(resp, "output_text", None)
    if text:
        return text
    # Fallback: stitch together text from the structured output items.
    chunks: list[str] = []
    for item in (getattr(resp, "output", None) or []):
        for part in (getattr(item, "content", None) or []):
            piece = getattr(part, "text", None)
            if piece:
                chunks.append(piece)
    text = "\n".join(chunks)
    if not text.strip():
        raise CVToolError(
            "The Responses API returned no text. If this is a reasoning model, "
            "raise CV_MAX_TOKENS / --max-tokens."
        )
    return text


# ---------------------------------------------------------------------------
# Step 3 — parse the reply on markers (tolerant of whitespace / stray text)
# ---------------------------------------------------------------------------
_END_RE = r"={2,}\s*END\s*={2,}"


def _strip_code_fences(text: str) -> str:
    """Remove a wrapping ```lang ... ``` fence if the model wrapped the whole
    section in one. The closing fence is only stripped when an opening fence
    was present, so content that merely *ends* with a code block stays intact."""
    text = text.strip()
    opener = re.match(r"^```[A-Za-z0-9_-]*[ \t]*\r?\n", text)
    if opener:
        text = text[opener.end():]
        text = re.sub(r"\r?\n```[ \t]*$", "", text)
    return text.strip()


def _find(label: str, text: str):
    # Tolerant: any run of '=' (>=2), optional spaces, the label, any run of '='.
    return re.search(rf"={{2,}}\s*{label}\s*={{2,}}", text, re.IGNORECASE)


def parse_response(text: str) -> tuple[str, str]:
    """Split the reply into (tex, cover). Raises CVToolError on malformed input."""
    if not text or not text.strip():
        raise CVToolError("The model returned an empty response.")

    tex_m = _find("TEX", text)
    cover_m = _find("COVER", text)

    if not tex_m or not cover_m:
        raise CVToolError(
            "Could not find the ===TEX=== / ===COVER=== markers in the model "
            "reply.\n--- first 600 chars of reply ---\n" + text[:600]
        )
    if cover_m.start() < tex_m.start():
        raise CVToolError("Markers are out of order (COVER appears before TEX).")

    tex = text[tex_m.end():cover_m.start()]
    # The cover runs from after ===COVER=== to the *last* ===END=== that follows
    # it (so a stray decorative "=== END ===" inside the body can't truncate it).
    cover_region = text[cover_m.end():]
    end_matches = list(re.finditer(_END_RE, cover_region, re.IGNORECASE))
    cover = cover_region[:end_matches[-1].start()] if end_matches else cover_region

    tex = _strip_code_fences(tex)
    cover = _strip_code_fences(cover)

    if "\\documentclass" not in tex:
        raise CVToolError(
            "The parsed LaTeX has no \\documentclass — the reply is malformed.\n"
            "--- first 600 chars of parsed LaTeX ---\n" + tex[:600]
        )
    if not cover.strip():
        raise CVToolError("The parsed cover letter is empty.")
    return tex, cover


# ---------------------------------------------------------------------------
# Step 4 — compile the LaTeX to PDF
# ---------------------------------------------------------------------------
# Common Windows install dirs to check when an engine isn't on PATH yet
# (e.g. right after installing MiKTeX, before the terminal is restarted).
_WINDOWS_ENGINE_DIRS = [
    r"%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64",
    r"%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin",
    r"%ProgramFiles%\MiKTeX\miktex\bin\x64",
    r"%ProgramFiles(x86)%\MiKTeX\miktex\bin",
    r"%LOCALAPPDATA%\Programs\Tectonic",
    r"%USERPROFILE%\.cargo\bin",
]


def find_executable(name: str) -> str | None:
    """Locate an engine on PATH, or (on Windows) in common install locations
    so a freshly-installed engine works without restarting the terminal."""
    found = shutil.which(name)
    if found:
        return found
    if os.name != "nt":
        return None
    candidates = [Path(os.path.expandvars(d)) / f"{name}.exe"
                  for d in _WINDOWS_ENGINE_DIRS]
    # TeX Live: <drive>\texlive\<year>\bin\windows\<name>.exe
    for base in (r"%SystemDrive%\texlive", r"%ProgramFiles%\texlive"):
        bdir = Path(os.path.expandvars(base))
        if bdir.is_dir():
            candidates += list(bdir.glob(f"*/bin/*/{name}.exe"))
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def detect_engine(preferred: str) -> str:
    """Resolve the LaTeX engine to use, honoring an explicit preference."""
    preferred = (preferred or "auto").lower()
    if preferred in ("tectonic", "pdflatex"):
        if find_executable(preferred):
            return preferred
        raise CVToolError(
            f"LaTeX engine '{preferred}' was requested but could not be found. "
            "Install it, or use --engine auto."
        )
    if preferred != "auto":
        raise CVToolError(
            f"Unknown engine '{preferred}' (use auto | tectonic | pdflatex)."
        )
    if find_executable("tectonic"):
        return "tectonic"
    if find_executable("pdflatex"):
        return "pdflatex"
    raise CVToolError(
        "No LaTeX engine found. Install one:\n"
        "  Tectonic (recommended): https://tectonic-typesetting.github.io/\n"
        "      Windows: choco install tectonic   |  cargo install tectonic\n"
        "  TeX Live (provides pdflatex): https://www.tug.org/texlive/\n"
        "      Windows: install MiKTeX (https://miktex.org/) instead.\n"
        "(If you just installed one, open a NEW terminal so PATH refreshes.)"
    )


def _run(cmd: list[str], cwd: Path,
         timeout: int | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, cwd=str(cwd),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
        timeout=timeout,
    )


def compile_tex(tex: str, engine: str, photo: str | None,
                jobname: str = "cv",
                timeout: int | None = None) -> tuple[bool, bytes | None, str]:
    """
    Write `tex` to a temp working dir, copy the photo next to it, and compile.
    Returns (ok, pdf_bytes_or_None, compiler_log). `timeout` bounds each engine
    pass so a wedged compiler can never hang the CLI or a server worker.
    """
    workdir = Path(tempfile.mkdtemp(prefix="cvtailor_"))
    try:
        tex_file = workdir / f"{jobname}.tex"
        tex_file.write_text(tex, encoding="utf-8")

        # Copy the portrait next to the .tex (template references it by name).
        if photo and Path(photo).is_file():
            shutil.copy2(photo, workdir / Path(photo).name)

        # Resolve the engine's full path (works even if PATH is stale).
        exe = find_executable(engine) or engine

        log = ""
        try:
            if engine == "tectonic":
                proc = _run([exe, "--chatter", "minimal", tex_file.name],
                            workdir, timeout)
                log = proc.stdout or ""
            else:
                # Run up to twice so cross-references / hyperlinks resolve;
                # stop early if a pass fails (a re-run yields nothing new).
                for _ in range(2):
                    proc = _run(
                        [exe, "-interaction=nonstopmode",
                         "-halt-on-error", "-file-line-error", tex_file.name],
                        workdir, timeout,
                    )
                    log = proc.stdout or ""
                    if proc.returncode != 0:
                        break
                # The .log file holds the most detailed error info.
                log_file = workdir / f"{jobname}.log"
                if log_file.is_file():
                    log = log_file.read_text(encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired as exc:
            partial = exc.stdout or ""
            if isinstance(partial, bytes):
                partial = partial.decode("utf-8", "replace")
            note = f"[compile timed out after {timeout}s — engine was killed]\n"
            return False, None, note + (log or "") + (partial or "")

        pdf_file = workdir / f"{jobname}.pdf"
        if pdf_file.is_file() and pdf_file.stat().st_size > 0:
            return True, pdf_file.read_bytes(), log
        return False, None, log
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Optional — self-healing compile
# ---------------------------------------------------------------------------
def fix_tex_with_llm(client, system: str, broken_tex: str, error_log: str, *,
                     model: str, api_mode: str, max_tokens: int) -> str:
    """Ask the model to repair LaTeX that failed to compile; return new .tex."""
    log_tail = (error_log or "(no log captured)")[-6000:]
    user = (
        "The LaTeX document below FAILED to compile. The compiler error log "
        "follows. Fix the LaTeX so it compiles cleanly with pdflatex/Tectonic. "
        "Preserve all content, styling and the 2-page layout; change only what "
        "is necessary to remove the errors.\n\n"
        "Return ONLY the corrected, COMPLETE LaTeX document between these exact "
        "markers, with no other text:\n"
        "===TEX===\n<corrected LaTeX>\n===END===\n\n"
        "==================== COMPILER LOG (tail) ====================\n"
        + log_tail
        + "\n\n==================== CURRENT LATEX ====================\n"
        + broken_tex
    )
    reply = call_model(client, system, user, model=model, api_mode=api_mode,
                       max_tokens=max_tokens)
    tex_m = _find("TEX", reply)
    end_m = _find("END", reply)
    if tex_m:
        if end_m and end_m.start() > tex_m.end():
            tex = reply[tex_m.end():end_m.start()]
        else:
            tex = reply[tex_m.end():]
    else:
        tex = reply
    tex = _strip_code_fences(tex)
    if "\\documentclass" not in tex:
        raise CVToolError("The self-heal reply did not contain a valid LaTeX document.")
    return tex


def _extract_tex(reply: str) -> str:
    """Pull a LaTeX document out of a ===TEX=== / ===END=== reply (markers
    tolerant and optional). Uses the LAST ===END=== after ===TEX=== so a stray
    'END' echoed inside the document cannot truncate it."""
    tex_m = _find("TEX", reply)
    if tex_m:
        region = reply[tex_m.end():]
    else:
        dc = reply.find("\\documentclass")   # no marker -> from \documentclass on
        region = reply[dc:] if dc != -1 else reply
    ends = list(re.finditer(_END_RE, region, re.IGNORECASE))
    tex = region[:ends[-1].start()] if ends else region
    tex = _strip_code_fences(tex)
    if "\\documentclass" not in tex:
        raise CVToolError("Reply did not contain a valid LaTeX document.")
    return tex


def _compile_with_heal(client, system, tex, engine, photo, cfg, info,
                       self_heal, label="Compiling"):
    """Compile; if it fails, let the model fix the LaTeX (bounded retries).
    Returns (ok, pdf_bytes, tex, log, heal_attempts)."""
    info(f"{label} with {engine} ...")
    ok, pdf_bytes, clog = compile_tex(tex, engine, photo,
                                      timeout=cfg["compile_timeout"])
    attempts = 0
    while not ok and self_heal and attempts < cfg["self_heal_retries"]:
        attempts += 1
        info(f"    compile failed — self-heal attempt {attempts}/"
             f"{cfg['self_heal_retries']} (sending log back to the model) ...")
        tex = fix_tex_with_llm(
            client, system, tex, clog,
            model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"],
        )
        ok, pdf_bytes, clog = compile_tex(tex, engine, photo,
                                          timeout=cfg["compile_timeout"])
    return ok, pdf_bytes, tex, clog, attempts


def count_pdf_pages(pdf_bytes: bytes | None, log: str = "") -> int | None:
    """Best-effort page count: parse the pdflatex log, else pypdf, else heuristic."""
    if log:
        m = re.search(r"Output written on [^()\n]*\((\d+)\s+pages?", log)
        if m:
            return int(m.group(1))
    if not pdf_bytes:
        return None
    try:
        import io
        from pypdf import PdfReader  # type: ignore
        return len(PdfReader(io.BytesIO(pdf_bytes)).pages)
    except Exception:
        pass
    # Heuristic fallback (unreliable under object-stream compression).
    try:
        n = len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))
        return n or None
    except Exception:
        return None


# ---- Accuracy pass A: JD analysis brief (claude.md Section 9, steps 1-3) ----
ANALYZE_TEMPLATE = """Analyze the job description (JD) below and produce a concise TAILORING BRIEF that will be used to tailor the CV and cover letter. Work through your Section 9 steps (identify role + employment type, extract from the JD, select projects), but OUTPUT ONLY the brief — no CV, no cover letter, no commentary.

Output these labelled lines (short):
- ROLE TYPE: AI/GenAI/LLM | Data Analyst/BI | Data Science/ML | Data Engineering | Software Engineering | Computer Vision | Product/Startup | Mixed
- EMPLOYMENT: Full-time | Internship/Working Student
- COMPANY: the hiring company / employer name exactly as written in the JD (or 'Unknown')
- EXACT TITLE: the role title to use in the header line and About-Me opener
- HEADER ROLE LINE: what replaces the subtitle role, e.g. "Data Analyst"
- ABOUT-ME OPENER: the exact opener required for this role type (per Section 6)
- TOP KEYWORDS: 8-12 tools/skills/concepts from the JD to surface, using ONLY ones the candidate genuinely has per the master CV; append "(gap)" to any the JD wants but the candidate lacks so they are NOT claimed
- TECH SKILLS TO SURFACE: which skill categories/items to push first
- PROJECTS: the max-2 projects to use, most relevant first, per the Section 4 table, each with a one-line why
- COMPANY HOOK: a specific company mission/product detail for cover-letter Para 4 (must be specific, not generic)
- MEASURABLE TARGETS: any numbers/outcomes the JD cares about to mirror

Keep it under ~250 words. Plain text. No markers, no code fences.

JOB DESCRIPTION:
--------------------------------------------------------------------------------
{jd}
"""


def analyze_jd(client, system: str, jd: str, cfg: dict) -> str:
    """Produce a short JD tailoring brief (claude.md Section 9 steps 1-3)."""
    return call_model(
        client, system, ANALYZE_TEMPLATE.format(jd=jd),
        model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"],
    ).strip()


# ---- Accuracy pass C: self-critique + revise against claude.md's rules ----
CRITIQUE_TEMPLATE = """Below are a tailored CV (LaTeX) and cover letter you produced for the JD. Do a strict self-audit against your own rules in the system prompt, then return corrected versions. Use ONLY facts, skills and projects that exist in the master CV — never invent employers, titles, dates, tools, metrics, or projects.

Check and FIX:
1. TRUTHFULNESS: remove or correct anything not grounded in Sections 1-3; no skill the candidate does not have.
2. CV TAILORING SCOPE: only the allowed changes (Technical Skills; Projects select/order/keywords; About-Me; header role line; and for DATA/ANALYTICS roles the Data-role variants: header CONTACT block (rule 5), Technical Skills block (rule 6 — Data-Analyst categories such as Visualization Tools and Statistical & Analytical Methods, NOT the AI ones), Certifications block (rule 7 — Google Data Analytics instead of IBM Generative AI Engineering), and the extra FIXED Professional Experience entry (rule 8 — Customer & Business Analytics Intern @ ARAI, reproduced verbatim, never altered)). For AI Engineer / GenAI / LLM / Agent roles keep the master header contact, master AI skill categories, master certifications, and do NOT add the ARAI entry, and keep the Freelance + TechCiti experience entries verbatim. For data/analytics roles the TechCiti bullets MAY be lightly keyword-reworded (small changes; keep the same facts); the ARAI entry stays verbatim, and NO Research Assistant entry is used (it has been removed everywhere). Preamble, macros, Education and spacing stay byte-for-byte the chosen template, and keep whatever page-break structure that template uses (the two-page master keeps its \\newpage; the Section 12A one-page template used in ONE-PAGE MODE has no \\newpage — do not add one).
3. HEADER ROLE LINE swapped to the target role (EXCEPT in ONE-PAGE MODE, where the role line and About Me stay fixed from the template — do not change them). ABOUT-ME: for the two-page CV it uses the correct role-type opener and is 64-66 words (never over 66); in ONE-PAGE MODE it stays fixed from the Section 12A/12B template and must not exceed 3 lines (do NOT expand it to 66 words). Either way it names no projects, no languages unless the JD asks, uses "Driven by" not "Passionate about", and has no em dashes.
4. TECHNICAL SKILLS + PROJECT bullets surface the JD's keywords in the JD's wording, only where genuine, JD-relevant items first.
5. COVER LETTER is a LaTeX document built from the Section 14 template — keep its preamble, header, photo and spacing byte-for-byte; change only the header role line, the LinkedIn (Link A for non-DA, the DA LinkedIn for Data Analyst/BI), and the five body paragraphs. It must stay one page. Body STRUCTURE (Section 5 — never change): exactly 5 paragraphs in order, within the line limits (P1<=4, P2<=4, P3<=5, P4<=4, P5<=3).
   - Para 1: three sentences. S1 = the fixed opener. S2 = EXACTLY "I am currently completing my Master's in Data Science at the University of Europe for Applied Sciences in Berlin, finishing in August 2026." S3 flexes 2-3 JD skills. NO "Master's student" in a full-time letter (allowed only in internship / working-student letters).
   - Para 2: opens "Through my 6-month internship at TechCiti Technologies, I gained practical experience in ...", names TechCiti + Python + SQL, picks the JD-relevant TechCiti skills (only verified Section 2 bullets), ends with a bridge to the JD.
   - Para 3: opens "The work closest to what [company] is building is my [project], ...", max 2 projects, 65/35, most relevant first, written as one narrative (not separate blocks), closing line ties both together.
   - Para 4: "I am particularly attracted to this position because of [a reason SPECIFIC to this company, not copy-pasteable]", strengths mirror the JD's language, and NO language sentence here.
   - Para 5: starts EXACTLY "I am fluent in English (C1) and have good German skills (B1)." (the only place language is mentioned), then a short thank-you.
   - Sign-off EXACTLY "Best regards," then the name (never "Kind regards").
6. ANTI-AI (Section 7): no banned words/phrases (e.g. leveraging, utilizing, delve, streamline, robust, seamless, passionate about, I am confident, Furthermore/Moreover), NO em dashes anywhere, do not start 3+ sentences in a row with "I", vary sentence length; run the Final Human Pass.

If a part is already correct, keep it unchanged. Return the FULL corrected CV and cover letter using these EXACT markers and nothing else (no commentary, no code fences):

===TEX===
<full corrected compilable LaTeX document>
===COVER===
<corrected cover letter text>
===END===

{brief_block}==================== CURRENT CV (LaTeX) ====================
{tex}

==================== CURRENT COVER LETTER ====================
{cover}
"""


def critique_and_revise(client, system: str, brief: str, tex: str, cover: str,
                        cfg: dict, overrides: str = "") -> tuple[str, str]:
    """One self-critique pass; returns possibly-revised (tex, cover). Falls back
    to the originals if the critique reply is malformed."""
    brief_block = ""
    if brief and brief.strip():
        brief_block = ("==================== TAILORING BRIEF ====================\n"
                       + brief.strip() + "\n\n")
    if overrides:
        brief_block = overrides + "\n" + brief_block
    reply = call_model(
        client, system,
        CRITIQUE_TEMPLATE.format(brief_block=brief_block, tex=tex, cover=cover),
        model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"],
    )
    try:
        return parse_response(reply)
    except CVToolError:
        return tex, cover


CRITIQUE_CV_TEMPLATE = """Below is a tailored CV (LaTeX) you produced for the JD. Audit it against your own rules and return a corrected version. Use ONLY facts, skills and projects in the master CV — never invent employers, titles, dates, tools, metrics, or projects.

Check and FIX:
1. TRUTHFULNESS: nothing that is not grounded in Sections 1-3.
2. CV TAILORING SCOPE: only the allowed changes (Technical Skills; Projects select/order/keywords; About-Me; header role line; and for DATA/ANALYTICS roles the Data-role variants: header CONTACT block (rule 5), Technical Skills block (rule 6 — Data-Analyst categories such as Visualization Tools and Statistical & Analytical Methods, NOT the AI ones), Certifications block (rule 7 — Google Data Analytics instead of IBM Generative AI Engineering), and the extra FIXED Professional Experience entry (rule 8 — Customer & Business Analytics Intern @ ARAI, reproduced verbatim, never altered)). For AI Engineer / GenAI / LLM / Agent roles keep the master header contact, master AI skill categories, master certifications, and do NOT add the ARAI entry, and keep the Freelance + TechCiti experience entries verbatim. For data/analytics roles the TechCiti bullets MAY be lightly keyword-reworded (small changes; keep the same facts); the ARAI entry stays verbatim, and NO Research Assistant entry is used (it has been removed everywhere). Preamble, macros, Education and spacing stay byte-for-byte the chosen template, and keep whatever page-break structure that template uses (the two-page master keeps its \\newpage; the Section 12A one-page template used in ONE-PAGE MODE has no \\newpage — do not add one).
3. HEADER ROLE LINE swapped to the target role (EXCEPT in ONE-PAGE MODE, where the role line and About Me stay fixed from the template — do not change them). ABOUT-ME: for the two-page CV it uses the correct role-type opener and is 64-66 words (never over 66); in ONE-PAGE MODE it stays fixed from the Section 12A/12B template and must not exceed 3 lines (do NOT expand it to 66 words). Either way it names no projects, no languages unless the JD asks, uses "Driven by" not "Passionate about", and has no em dashes.
4. TECHNICAL SKILLS + PROJECT bullets surface the JD's keywords in the JD's wording, only where genuine, JD-relevant items first.
5. Must still compile and match the requested page count — two pages by default, or exactly ONE page when ONE-PAGE MODE is set in the notes above (Section 12A one-page template).

If a part is already correct, keep it. Return the FULL corrected LaTeX between these EXACT markers, nothing else (no commentary, no code fences):
===TEX===
<corrected LaTeX>
===END===

{brief_block}==================== CURRENT CV (LaTeX) ====================
{tex}
"""


def critique_cv(client, system: str, brief: str, tex: str, cfg: dict,
                overrides: str = "") -> str:
    """One self-critique pass on the CV only; returns the possibly-revised .tex."""
    brief_block = ""
    if brief and brief.strip():
        brief_block = ("==================== TAILORING BRIEF ====================\n"
                       + brief.strip() + "\n\n")
    if overrides:
        brief_block = overrides + "\n" + brief_block
    reply = call_model(
        client, system, CRITIQUE_CV_TEMPLATE.format(brief_block=brief_block, tex=tex),
        model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"],
    )
    try:
        return _extract_tex(reply)
    except CVToolError:
        return tex


# ---- Accuracy pass E: page-fit (regenerate the .tex to hit the page target) --
REFIT_TEMPLATE = """The tailored CV compiled to {actual} page(s), but it MUST be exactly {target} page(s). {direction}

Adjust ONLY within your allowed CV tailoring scope (Technical Skills wording/order, Project bullet wording/selection, the About-Me text, and the spacing that already exists in the template). Keep everything else byte-for-byte identical, including the template's existing page-break structure and the photo logic. Do not invent content. Keep it fully compilable.

Return ONLY the corrected, COMPLETE LaTeX document between these exact markers, no other text:
===TEX===
<corrected LaTeX>
===END===

==================== CURRENT LATEX ====================
{tex}
"""


def refit_pages(client, system: str, tex: str, actual: int, target: int,
                cfg: dict) -> str:
    """Ask the model to adjust the .tex so it renders exactly `target` pages."""
    if actual > target and target == 1:
        # One-page mode: never drop below two projects and never touch the
        # fixed experience — shorten by tightening wording / trimming skills.
        direction = ("It is too long for ONE page. Shorten it by TIGHTENING the "
                     "wording of the project bullets and by trimming the least "
                     "JD-relevant Technical Skills items. Keep EXACTLY TWO projects "
                     "— do NOT drop a project — and keep the Professional Experience "
                     "and the fixed About Me unchanged. Make the two projects' "
                     "bullets more concise until it fits one page.")
    elif actual > target:
        direction = ("It is too long. Shorten it AGGRESSIVELY so it fits within "
                     f"{target} page(s): tighten wording, cut the least JD-relevant "
                     "project bullets and skill items, and if still over, remove the "
                     "single least-relevant project entirely. NEVER shorten, reword "
                     "or drop the fixed Customer & Business Analytics Intern (ARAI) "
                     "experience entry (Section 13 rule 8) — trim other things "
                     "instead. Keep the document valid and cohesive.")
    else:
        direction = ("It is too short. Expand the most JD-relevant project "
                     "bullets and skills with genuine detail (no invention), so "
                     f"it fills exactly {target} page(s).")
    reply = call_model(
        client, system,
        REFIT_TEMPLATE.format(actual=actual, target=target, direction=direction,
                              tex=tex),
        model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"],
    )
    return _extract_tex(reply)


# ---- Accuracy pass: deterministic About-Me word-fit (claude.md: 64-66 words) -
# Locates the About-Me body between \cvsection{About Me} and the next section /
# comment, so we can count its words and splice a rewrite back in.
_ABOUT_RE = re.compile(
    r"(\\cvsection\{About Me\}[ \t]*\r?\n)(.*?)"
    r"(\r?\n[ \t]*\r?\n%|\r?\n\\cvsection)", re.S)


def wordfit_about_me(client, system: str, tex: str, cfg: dict, info,
                     lo: int = 64, hi: int = 66) -> str:
    """If the About-Me is outside lo..hi words, rewrite just that paragraph."""
    m = _ABOUT_RE.search(tex)
    if not m:
        return tex  # can't locate it — leave the document untouched
    about = m.group(2).strip()
    n = len(about.split())
    if lo <= n <= hi:
        return tex
    verb = "Expand" if n < lo else "Tighten"
    info(f"    About-Me word-fit: {n} words -> {lo}-{hi} ...")
    user = (
        f"The CV's About Me is currently {n} words; it MUST be {lo}-{hi} words "
        f"(never over {hi}). {verb} it to land in that band, following all your "
        "Section 6 About-Me rules: keep the correct role-type opener, mirror the "
        "JD keywords, use 'Driven by' (not 'Passionate about'), name no projects, "
        "no languages unless the JD asks, and no em dashes. Return ONLY the "
        "rewritten About Me as one plain paragraph — no markers, no labels, no "
        "code fences.\n\nCURRENT ABOUT ME:\n" + about
    )
    new_about = _strip_code_fences(call_model(
        client, system, user, model=cfg["model"], api_mode=cfg["api_mode"],
        max_tokens=cfg["max_tokens"]).strip()).strip()
    words = len(new_about.split())
    if not new_about or words < 40 or words > 90 or "\\" in new_about[:15]:
        info("      word-fit reply unusable; keeping the original About Me.")
        return tex
    return tex[:m.start(2)] + new_about + tex[m.end(2):]


# ---------------------------------------------------------------------------
# Company name (for the per-company output folder)
# ---------------------------------------------------------------------------
def extract_company(cover: str, jd: str = "") -> str:
    """Pull the company name from the cover letter's fixed opener
    ("...interest in the [role] position at [Company].") with JD fallback."""
    if cover:
        m = re.search(r"position at\s+(.+?)\.(?:\s|$)", cover, re.IGNORECASE)
        if not m:
            m = re.search(r"position at\s+(.+?)(?:[.\n]|$)", cover, re.IGNORECASE)
        if m and m.group(1).strip():
            return m.group(1).strip()
    m = re.search(r"(?im)^[ \t]*company\b[ \t]*[:\-][ \t]*(.+?)[ \t]*$", jd or "")
    if m and m.group(1).strip():
        return m.group(1).strip()
    return "Company"


def _company_from_brief(brief: str) -> str | None:
    """Read the COMPANY line from the analysis brief, if present and real."""
    m = re.search(r"(?im)^[ \t*-]*company(?:\s*name)?[ \t]*[:\-][ \t]*(.+?)[ \t]*$",
                  brief or "")
    if m:
        c = m.group(1).strip().strip("*").strip()
        if c and c.lower() not in ("unknown", "n/a", "none", "company", "-", ""):
            return c
    return None


def _company_llm(client, system: str, jd: str, cfg: dict) -> str | None:
    """Last-resort company extraction via a small model call (CV-only path)."""
    try:
        out = call_model(
            client, system,
            "From the job description below, reply with ONLY the hiring company / "
            "employer name and nothing else. If it is not stated, reply exactly "
            "Unknown.\n\nJOB DESCRIPTION:\n" + (jd or "")[:4000],
            model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=2000,
        )
        name = (out or "").strip().splitlines()[0].strip().strip('"\'.*')
        if name and name.lower() != "unknown":
            return name
    except Exception:
        pass
    return None


def resolve_company(brief: str, cover: str, jd: str,
                    client=None, system: str = "", cfg: dict | None = None) -> str:
    """Best company name for the folder: brief -> cover/JD -> LLM -> 'Company'."""
    name = _company_from_brief(brief)
    if name:
        return name
    name = extract_company(cover, jd)
    if name and name != "Company":
        return name
    if client is not None and cfg is not None:
        name = _company_llm(client, system, jd, cfg)
        if name:
            return name
    return "Company"


def _safe_name(name: str, fallback: str = "Company") -> str:
    """Sanitize a string into a safe Windows/Unix folder name."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name or "")
    name = re.sub(r"\s+", " ", name).strip().rstrip(". ").strip()
    return name[:80].strip() or fallback


# ---------------------------------------------------------------------------
# Step 6 — save outputs
# ---------------------------------------------------------------------------
def _stamp() -> str:
    """Timestamp + short random suffix — unique even when two requests land in
    the same second (e.g. concurrent server calls), so outputs never collide."""
    return datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:4]


def save_outputs(output_dir: str, tex: str, cover: str, pdf_bytes: bytes,
                 company: str = "Company", prefix: str = "CV",
                 cover_pdf_bytes: bytes | None = None,
                 info=lambda _m: None) -> dict:
    """Save into <output_dir>/<current-month>/<Company>/ with upload-friendly
    filenames. Re-running for the same company overwrites (latest wins)."""
    month = datetime.now().strftime("%B").lower()
    prefix = _safe_name(prefix, "CV")
    out = Path(output_dir) / month / _safe_name(company)
    out.mkdir(parents=True, exist_ok=True)
    tex_path = out / f"{prefix}_CV.tex"
    pdf_path = out / f"{prefix}_CV.pdf"
    tex_path.write_text(tex, encoding="utf-8")
    pdf_path.write_bytes(pdf_bytes)
    paths = {"tex": str(tex_path), "pdf": str(pdf_path), "folder": str(out)}
    if cover_pdf_bytes:
        # Cover is a compiled LaTeX document -> save both .pdf and .tex.
        cover_tex = out / f"{prefix}_Cover_Letter.tex"
        cover_pdf = out / f"{prefix}_Cover_Letter.pdf"
        cover_tex.write_text(cover or "", encoding="utf-8")
        cover_pdf.write_bytes(cover_pdf_bytes)
        paths["cover_tex"] = str(cover_tex)
        paths["cover"] = str(cover_pdf)
    elif cover and cover.strip():
        # Plain-text cover (e.g. user-pasted) -> save .txt.
        cover_txt = out / f"{prefix}_Cover_Letter.txt"
        cover_txt.write_text(cover, encoding="utf-8")
        paths["cover"] = str(cover_txt)
    info(f"Saved to: {out}")
    for key in ("pdf", "tex", "cover", "cover_tex"):
        if key in paths:
            info(f"    {Path(paths[key]).name}")
    return paths


def _save_debug(output_dir: str, tex: str, log: str,
                stamp: str | None = None) -> dict:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = stamp or _stamp()
    tex_path = out / f"FAILED_cv_{stamp}.tex"
    log_path = out / f"FAILED_cv_{stamp}.log"
    tex_path.write_text(tex, encoding="utf-8")
    log_path.write_text(log or "(no log)", encoding="utf-8")
    return {"tex": str(tex_path), "log": str(log_path)}


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
@dataclass
class PipelineResult:
    tex: str                       # CV LaTeX
    cover: str                     # cover-letter LaTeX (or plain text / "")
    pdf_bytes: bytes               # compiled CV PDF
    engine: str
    heal_attempts: int = 0
    pages: int | None = None
    page_fit_iters: int = 0
    analyzed: bool = False
    critiqued: bool = False
    company: str = ""
    cover_pdf_bytes: bytes | None = None   # compiled cover-letter PDF (if any)
    cover_pages: int | None = None
    keywords: dict | None = None           # JD keyword / ATS-match report
    saved: dict = field(default_factory=dict)


def run_pipeline(jd_text: str, *, config: dict | None = None,
                 self_heal: bool = True, save: bool = True, log_fn=None,
                 make_cover: bool = True, cover_text: str | None = None,
                 projects: list[str] | None = None,
                 role_hint: str | None = None,
                 cover_projects: list[str] | None = None,
                 want_keywords: bool = False,
                 language: str = "english") -> PipelineResult:
    """
    Full pipeline: JD text -> tailored, compiled CV (+ optional cover letter).

    Cover letter behaviour:
      - cover_text given        -> CV only; that text is used/saved as the cover.
      - make_cover True (default)-> the model also writes a tailored cover letter.
      - make_cover False         -> CV only, no cover letter.

    Shared by the CLI and the FastAPI server (no duplicated logic).
    """
    cfg = {**CONFIG, **(config or {})}
    info = log_fn or (lambda _m: None)

    jd_text = (jd_text or "").strip()
    if not jd_text:
        raise CVToolError("The job description is empty.")
    max_jd = cfg.get("max_jd_chars") or 16000
    if len(jd_text) > max_jd:
        info(f"    (job description is very long — using the first {max_jd} characters)")
        jd_text = jd_text[:max_jd]

    # Skill file = single source of truth.
    claude_md = Path(cfg["claude_md"])
    if not claude_md.is_file():
        raise CVToolError(
            f"Skill file not found: '{claude_md}'. This file (the master CV, "
            "tailoring rules and cover-letter format) is required. Place it next "
            "to this script or set CV_CLAUDE_MD / --claude-md."
        )
    system = claude_md.read_text(encoding="utf-8")
    if not system.strip():
        raise CVToolError(f"Skill file '{claude_md}' is empty.")

    # Portrait photo (optional — template renders a placeholder if missing).
    photo: str | None = cfg["photo"]
    if not (photo and Path(photo).is_file()):
        info(f"WARNING: photo '{cfg['photo']}' not found — the CV will render a "
             "placeholder box.")
        photo = None

    # Resolve the engine up front, before spending an API call.
    info(f"Detecting LaTeX engine (configured: {cfg['engine']}) ...")
    engine = detect_engine(cfg["engine"])
    info(f"    engine: {engine}")

    provider = resolve_provider(cfg)
    info(f"Using model '{cfg['model']}' via {provider}/{cfg['api_mode']}.")
    client = get_client(cfg)

    # --- Step A: JD analysis brief (claude.md Section 9, steps 1-3) ---
    brief = ""
    if cfg.get("analyze_jd"):
        info("Analyzing the JD (role type, keywords, project selection) ...")
        brief = analyze_jd(client, system, jd_text, cfg)

    # --- Step B: generate (CV + cover letter, or CV only) ---
    ai_cover = (cover_text is None) and make_cover
    overrides = _selection_block(projects, role_hint,
                                 cover_projects if ai_cover else None)
    overrides += _page_mode_block(cfg.get("target_pages"), role_hint)
    if overrides:
        info("    applying your role / project / page selection ...")
    if ai_cover:
        info("Generating tailored CV + cover letter ...")
        reply = call_model(
            client, system, build_generation_prompt(jd_text, brief) + overrides,
            model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"],
        )
        tex, cover = parse_response(reply)
    else:
        info("Generating tailored CV ...")
        reply = call_model(
            client, system, build_cv_only_prompt(jd_text, brief) + overrides,
            model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"],
        )
        tex = _extract_tex(reply)
        cover = (cover_text or "").strip()
    info(f"    LaTeX: {len(tex)} chars"
         + (f"  |  cover letter: {len(cover)} chars" if cover else "  |  no cover letter"))

    # --- Step C: self-critique + revise against claude.md's rules ---
    critiqued = False
    if cfg.get("self_critique"):
        if ai_cover:
            info("Self-critique / revision pass (truthfulness, rules, anti-AI) ...")
            tex, cover = critique_and_revise(client, system, brief, tex, cover, cfg,
                                             overrides=overrides)
        else:
            info("Self-critique / revision pass (CV) ...")
            tex = critique_cv(client, system, brief, tex, cfg, overrides=overrides)
        critiqued = True

    # --- About-Me word-fit (deterministic 64-66 words) ---
    # Skip in one-page mode: the one-page About Me is fixed at max 3 lines
    # (Section 12A/12B), not the 64-66-word two-page length.
    if cfg.get("aboutme_wordfit") and cfg.get("target_pages") != 1:
        tex = wordfit_about_me(client, system, tex, cfg, info)

    # --- One-page mode: enforce exactly two projects (deterministic backstop) ---
    if cfg.get("target_pages") == 1:
        capped = _cap_projentries(tex, 2)
        if capped != tex:
            info("    one-page: trimmed extra project(s) to keep exactly two.")
            tex = capped

    # --- Optional: translate the finished documents to German ---
    if (language or "english").lower() == "german":
        info("Translating CV to German ...")
        try:
            tex = translate_latex(client, tex, "cv", cfg)
        except CVToolError as exc:
            info(f"    CV translation issue: {exc}")
        if cover and "\\documentclass" in cover:
            info("Translating cover letter to German ...")
            try:
                cover = translate_latex(client, cover, "cover", cfg)
            except CVToolError as exc:
                info(f"    cover translation issue: {exc}")

    # --- Step D: compile (with self-heal) ---
    ok, pdf_bytes, tex, clog, heal = _compile_with_heal(
        client, system, tex, engine, photo, cfg, info, self_heal)
    if not ok or pdf_bytes is None:
        dbg = _save_debug(cfg["output_dir"], tex, clog)
        raise CVToolError(
            "LaTeX compilation failed"
            + (f" after {heal} self-heal attempt(s)" if heal else "")
            + ".\nThe failing .tex and the compiler log were saved for inspection:\n"
            + f"    {dbg['tex']}\n    {dbg['log']}\n\n"
            + "--- compiler log tail ---\n"
            + ((clog or "(none)")[-1500:])
        )
    pages = count_pdf_pages(pdf_bytes, clog)
    info(f"    PDF compiled ({pages if pages else '?'} page(s)).")

    # --- Step E: page-fit loop (claude.md's CV is meant to be 2 pages) ---
    target = cfg.get("target_pages") or 0
    fit_iters = 0
    if target and pages and pages != target:
        best = (pages, pdf_bytes, tex, clog)  # closest-to-target wins
        while pages != target and fit_iters < cfg["page_fit_retries"]:
            fit_iters += 1
            info(f"    page-fit {fit_iters}/{cfg['page_fit_retries']}: "
                 f"{pages} page(s), target {target} — adjusting ...")
            try:
                new_tex = refit_pages(client, system, tex, pages, target, cfg)
            except CVToolError as exc:
                info(f"      page-fit skipped: {exc}")
                break
            if target == 1:  # keep the two-project cap through refits
                new_tex = _cap_projentries(new_tex, 2)
            ok2, pdf2, new_tex, clog2, heal2 = _compile_with_heal(
                client, system, new_tex, engine, photo, cfg, info, self_heal,
                label="    re-compiling")
            heal += heal2
            if not ok2 or pdf2 is None:
                info("      page-fit recompile failed; keeping best so far.")
                break
            new_pages = count_pdf_pages(pdf2, clog2)
            if new_pages is None:
                info("      page-fit: could not measure the new page count; stopping.")
                break
            tex, pdf_bytes, clog, pages = new_tex, pdf2, clog2, new_pages
            if new_pages == target or abs(new_pages - target) < abs(best[0] - target):
                best = (new_pages, pdf2, new_tex, clog2)
            if new_pages == target:
                break
        pages, pdf_bytes, tex, clog = best
        info(f"    page-fit done: {pages} page(s)"
             + ("" if pages == target else f" (target {target}; using closest)"))

    # --- Compile the cover letter (now a LaTeX document of its own) ---
    cover_pdf_bytes = None
    cover_pages = None
    if cover and "\\documentclass" in cover:
        ok_c, cover_pdf_bytes, cover, clog_c, heal_c = _compile_with_heal(
            client, system, cover, engine, photo, cfg, info, self_heal,
            label="Compiling cover letter")
        heal += heal_c
        if ok_c and cover_pdf_bytes:
            cover_pages = count_pdf_pages(cover_pdf_bytes, clog_c)
            info(f"    Cover letter compiled "
                 f"({cover_pages if cover_pages else '?'} page(s)).")
        else:
            info("    WARNING: cover letter failed to compile; keeping its .tex.")
            cover_pdf_bytes = None

    kw_report = None
    if want_keywords:
        info("Building keyword / ATS-match report ...")
        try:
            kws = extract_keywords(client, system, jd_text, cfg)
            kw_report = keyword_report(kws, tex)
            info(f"    ATS match: {kw_report['match_pct']}% "
                 f"({kw_report['present']}/{kw_report['total']} keywords on the CV)")
        except Exception as exc:
            info(f"    (keyword report skipped: {exc})")

    company = resolve_company(brief, cover, jd_text, client, system, cfg)
    result = PipelineResult(
        tex=tex, cover=cover, pdf_bytes=pdf_bytes, engine=engine,
        heal_attempts=heal, pages=pages, page_fit_iters=fit_iters,
        analyzed=bool(brief), critiqued=critiqued, company=company,
        cover_pdf_bytes=cover_pdf_bytes, cover_pages=cover_pages, keywords=kw_report)
    if save:
        result.saved = save_outputs(
            cfg["output_dir"], tex, cover, pdf_bytes,
            company=company, prefix=cfg.get("file_prefix", "CV"),
            cover_pdf_bytes=cover_pdf_bytes, info=info)
    return result


# ---------------------------------------------------------------------------
# Revise — apply a free-text change to an existing CV (+ cover) and recompile
# ---------------------------------------------------------------------------
REVISE_TEMPLATE = """You previously produced the CV (LaTeX) and cover letter below for the candidate. The user now wants this change applied:

CHANGE REQUEST:
{instruction}

Apply ONLY that change (plus anything strictly necessary to keep the documents valid and consistent with your system-prompt rules). Keep everything else exactly as it is. The CV must stay fully compilable and follow Section 13; the cover letter must keep its fixed 5-paragraph structure and the anti-AI rules. Never invent anything not in the master CV.

Return the FULL updated CV and cover letter using these EXACT markers and nothing else (no commentary, no code fences):
===TEX===
<updated compilable LaTeX>
===COVER===
<updated cover letter>
===END===

==================== CURRENT CV (LaTeX) ====================
{tex}

==================== CURRENT COVER LETTER ====================
{cover}
"""

REVISE_CV_TEMPLATE = """You previously produced the CV (LaTeX) below for the candidate. The user now wants this change applied:

CHANGE REQUEST:
{instruction}

Apply ONLY that change (plus anything strictly necessary to keep it valid and consistent with your system-prompt rules). Keep everything else exactly as it is. The CV must stay fully compilable and follow Section 13. Never invent anything not in the master CV.

Return the FULL updated CV using these EXACT markers and nothing else (no commentary, no code fences):
===TEX===
<updated compilable LaTeX>
===END===

==================== CURRENT CV (LaTeX) ====================
{tex}
"""


def revise_pipeline(tex: str, cover: str | None, instruction: str, *,
                    config: dict | None = None, save: bool = True, log_fn=None,
                    company: str = "Company",
                    keywords: list[dict] | None = None) -> PipelineResult:
    """Apply a free-text change request to an existing CV (and cover, if any),
    recompile, and (optionally) save. Used by the web app's chat box."""
    cfg = {**CONFIG, **(config or {})}
    info = log_fn or (lambda _m: None)

    instruction = (instruction or "").strip()
    if not instruction:
        raise CVToolError("No change was requested.")
    if not tex or "\\documentclass" not in tex:
        raise CVToolError("There is no current CV to revise.")

    claude_md = Path(cfg["claude_md"])
    if not claude_md.is_file():
        raise CVToolError(f"Skill file not found: '{claude_md}'.")
    system = claude_md.read_text(encoding="utf-8")

    photo = cfg["photo"] if Path(cfg["photo"]).is_file() else None
    engine = detect_engine(cfg["engine"])
    client = get_client(cfg)

    has_cover = bool(cover and cover.strip())
    info(f"Applying change: {instruction[:90]} ...")
    if has_cover:
        reply = call_model(
            client, system,
            REVISE_TEMPLATE.format(instruction=instruction, tex=tex, cover=cover),
            model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"])
        new_tex, new_cover = parse_response(reply)
    else:
        reply = call_model(
            client, system,
            REVISE_CV_TEMPLATE.format(instruction=instruction, tex=tex),
            model=cfg["model"], api_mode=cfg["api_mode"], max_tokens=cfg["max_tokens"])
        new_tex = _extract_tex(reply)
        new_cover = cover or ""

    ok, pdf_bytes, new_tex, clog, heal = _compile_with_heal(
        client, system, new_tex, engine, photo, cfg, info, True, label="Recompiling CV")
    if not ok or pdf_bytes is None:
        dbg = _save_debug(cfg["output_dir"], new_tex, clog)
        raise CVToolError(
            "The revised CV failed to compile.\nSaved for inspection:\n"
            f"    {dbg['tex']}\n    {dbg['log']}\n\n--- log tail ---\n"
            + ((clog or "(none)")[-1200:]))
    pages = count_pdf_pages(pdf_bytes, clog)
    info(f"    CV compiled ({pages if pages else '?'} page(s)).")

    # Recompile the cover letter if it is a LaTeX document.
    cover_pdf_bytes = None
    cover_pages = None
    if new_cover and "\\documentclass" in new_cover:
        ok_c, cover_pdf_bytes, new_cover, clog_c, heal_c = _compile_with_heal(
            client, system, new_cover, engine, photo, cfg, info, True,
            label="Recompiling cover letter")
        heal += heal_c
        if ok_c and cover_pdf_bytes:
            cover_pages = count_pdf_pages(cover_pdf_bytes, clog_c)
            info(f"    Cover letter compiled "
                 f"({cover_pages if cover_pages else '?'} page(s)).")
        else:
            cover_pdf_bytes = None

    kw_report = keyword_report(keywords, new_tex) if keywords else None
    result = PipelineResult(tex=new_tex, cover=new_cover, pdf_bytes=pdf_bytes,
                            engine=engine, heal_attempts=heal, pages=pages,
                            company=company, cover_pdf_bytes=cover_pdf_bytes,
                            cover_pages=cover_pages, keywords=kw_report)
    if save:
        result.saved = save_outputs(cfg["output_dir"], new_tex, new_cover, pdf_bytes,
                                    company=company, prefix=cfg.get("file_prefix", "CV"),
                                    cover_pdf_bytes=cover_pdf_bytes, info=info)
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cv_tailor",
        description="JD -> tailored CV (LaTeX/PDF) + cover letter, via your "
                    "OpenAI model + local LaTeX. All content lives in claude.md.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Examples:\n"
               "  python cv_tailor.py job.txt\n"
               "  python cv_tailor.py < job.txt\n"
               "  python cv_tailor.py            (then paste, Ctrl+Z Enter / Ctrl+D)\n"
               "  python cv_tailor.py job.txt --model gpt-5.4 --engine tectonic",
    )
    p.add_argument("jd", nargs="?",
                   help="Path to a job-description file. Omit to read stdin (paste mode).")
    p.add_argument("--model", help="OpenAI model id (default: CV_MODEL or 'gpt-5.4').")
    p.add_argument("--api-mode", choices=["chat", "responses"],
                   help="OpenAI API surface (default: CV_API_MODE or 'chat').")
    p.add_argument("--engine", choices=["auto", "tectonic", "pdflatex"],
                   help="LaTeX engine (default: CV_LATEX_ENGINE or 'auto').")
    p.add_argument("--claude-md", help="Path to the skill file (default 'claude.md').")
    p.add_argument("--out", help="Output directory (default 'outputs').")
    p.add_argument("--max-tokens", type=int, help="Max output tokens for the model call.")
    p.add_argument("--no-self-heal", action="store_true",
                   help="Disable LLM self-healing of LaTeX compile errors.")
    p.add_argument("--no-analyze", action="store_true",
                   help="Skip the JD-analysis brief pass.")
    p.add_argument("--no-critique", action="store_true",
                   help="Skip the self-critique / revision pass.")
    p.add_argument("--target-pages", type=int, metavar="N",
                   help="Target CV page count (default 2; 0 disables page-fit).")
    p.add_argument("--no-page-fit", action="store_true",
                   help="Disable the page-fit loop (same as --target-pages 0).")
    p.add_argument("--no-wordfit", action="store_true",
                   help="Disable the About-Me 64-66 word refit.")
    p.add_argument("--no-cover", action="store_true",
                   help="Generate the CV only (no cover letter).")
    p.add_argument("--language", choices=["english", "german"],
                   help="Output language (default english; german translates it).")
    p.add_argument("--print-cover", action="store_true",
                   help="Also print the cover letter to stdout at the end.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    cfg = dict(CONFIG)
    if args.model:
        cfg["model"] = args.model
    if args.api_mode:
        cfg["api_mode"] = args.api_mode
    if args.engine:
        cfg["engine"] = args.engine
    if args.claude_md:
        cfg["claude_md"] = args.claude_md
    if args.out:
        cfg["output_dir"] = args.out
    if args.max_tokens:
        cfg["max_tokens"] = args.max_tokens
    if args.no_analyze:
        cfg["analyze_jd"] = False
    if args.no_critique:
        cfg["self_critique"] = False
    if args.target_pages is not None:
        cfg["target_pages"] = args.target_pages
    if args.no_page_fit:
        cfg["target_pages"] = 0
    if args.no_wordfit:
        cfg["aboutme_wordfit"] = False

    def info(msg: str) -> None:
        print(msg, file=sys.stderr, flush=True)

    try:
        info("Reading job description ...")
        jd = read_jd(args.jd, info)
        result = run_pipeline(
            jd, config=cfg, self_heal=not args.no_self_heal, save=True, log_fn=info,
            make_cover=not args.no_cover, language=(args.language or "english"),
        )
    except CVToolError as exc:
        info("\nERROR: " + str(exc))
        return 1
    except KeyboardInterrupt:
        info("\nInterrupted.")
        return 130

    extras = [f"engine: {result.engine}", f"{result.pages or '?'} pages"]
    if result.analyzed:
        extras.append("analyzed")
    if result.critiqued:
        extras.append("critiqued")
    if result.heal_attempts:
        extras.append(f"self-heal x{result.heal_attempts}")
    if result.page_fit_iters:
        extras.append(f"page-fit x{result.page_fit_iters}")
    info(f"\nDone — {result.company}.  (" + ", ".join(extras) + ")")
    # stdout: the compiled PDF path (handy for piping / scripting).
    print(result.saved.get("pdf", ""))
    if args.print_cover:
        print("\n===== COVER LETTER =====\n")
        print(result.cover)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
