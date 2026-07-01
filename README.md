# JD → Tailored CV + Cover Letter

A small local tool: paste a **job description (JD)** and it produces, tailored to
that JD:

1. a tailored **CV** as LaTeX (`.tex`) **compiled to PDF**, and
2. a tailored **cover letter** as text.

The tailoring is done by **your OpenAI model**; the LaTeX is compiled to PDF
**locally**. All CV / cover-letter content and the tailoring rules live in
**`claude.md`** (the single source of truth) — this tool only *orchestrates*:
read JD → call model → parse → compile → save.

---

## What's in here

| File | Purpose |
|------|---------|
| `cv_tailor.py` | The CLI + the whole pipeline (importable functions). |
| `server.py` | Optional FastAPI server mode (reuses the same pipeline). |
| `claude.md` | **You provide this.** Master CV (LaTeX) + tailoring + cover-letter rules. |
| `DSC_9502 copy1.jpg` | **You provide this.** Portrait photo the LaTeX references. |
| `requirements.txt` | Python dependencies. |
| `.env.example` | Template for your config (copy to `.env`). |
| `sample_jd.txt` | A sample JD to test with. |
| `outputs/` | Generated `.tex`, `.pdf` and cover `.txt` (created on first run). |

> `claude.md` and `DSC_9502 copy1.jpg` are **required at runtime**. If the photo
> is missing the CV still compiles (the template renders a placeholder box); if
> `claude.md` is missing the tool stops with a clear error.

---

## 1. Install

### a) Python dependencies (3.10+)

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

> The `fastapi` / `uvicorn` lines are only needed for the optional server mode.

### b) A LaTeX engine (one of these)

The tool auto-detects **Tectonic** first, then **pdflatex**.

**Tectonic (recommended — single binary, fetches packages on demand):**

- Windows: `choco install tectonic` *(or)* `cargo install tectonic`
- macOS: `brew install tectonic`
- Linux: see <https://tectonic-typesetting.github.io/>

**TeX Live / MiKTeX (provides `pdflatex`):**

- Windows: install **MiKTeX** — <https://miktex.org/>
- macOS: **MacTeX** — <https://www.tug.org/mactex/>
- Linux: `sudo apt install texlive-latex-recommended texlive-latex-extra` (or full TeX Live)

Verify one of these works:

```bash
tectonic --version
# or
pdflatex --version
```

---

## 2. Set your API key

Keys are read from the environment (never hardcoded). The tool supports both
**standard OpenAI** and **Azure OpenAI** and auto-detects which to use. The
easiest way is a `.env` file (copy `.env.example` → `.env`); it's loaded
automatically and is git-ignored.

**Standard OpenAI:**

```ini
CV_PROVIDER=openai
OPENAI_API_KEY=sk-...
CV_MODEL=gpt-5.4        # your exact model id
```

**Azure OpenAI:**

```ini
CV_PROVIDER=azure
AZURE_OPENAI_API_KEY=...
AZURE_OPENAI_API_BASE=https://<resource>.openai.azure.com/
AZURE_OPENAI_API_VERSION=2025-01-01-preview
AZURE_OPENAI_DEPLOYMENT_NAME=gpt-5.4   # the deployment name == CV_MODEL
```

> For **Azure**, the model you call is the **deployment name**. `CV_MODEL`
> defaults to `AZURE_OPENAI_DEPLOYMENT_NAME`, so usually you don't set it twice.
> With `CV_PROVIDER=auto` (the default) the tool uses Azure automatically when
> `AZURE_OPENAI_API_KEY` + `AZURE_OPENAI_API_BASE` are present.

You can also export them instead of using `.env`:

```powershell
# PowerShell (Azure example)
$env:AZURE_OPENAI_API_KEY = "..."
$env:AZURE_OPENAI_API_BASE = "https://<resource>.openai.azure.com/"
$env:AZURE_OPENAI_DEPLOYMENT_NAME = "gpt-5.4"
```

---

## 3. Run

### File mode

```bash
python cv_tailor.py sample_jd.txt
```

### Paste mode (stdin)

```bash
python cv_tailor.py
# then paste the JD and press:  Ctrl+Z then Enter (Windows)  /  Ctrl+D (macOS/Linux)
```

### Pipe mode

```bash
python cv_tailor.py < sample_jd.txt
type sample_jd.txt | python cv_tailor.py     # Windows
```

Outputs are organized by **month** and **company** (the company name is read
automatically from the cover letter's opening line):

```
applications/
└── july/                              ← current month (auto)
    └── Example Analytics Co/          ← company (from the JD)
        ├── Yogaraja_Adithya_Somasundar_CV.pdf
        ├── Yogaraja_Adithya_Somasundar_CV.tex
        └── Yogaraja_Adithya_Somasundar_Cover_Letter.txt
```

Re-running for the same company overwrites that folder (latest wins). Change the
base folder with `CV_OUTPUT_DIR` / `--out` and the filename prefix with
`CV_FILE_PREFIX`.

Progress is printed to **stderr**; the compiled **PDF path** is printed to
**stdout** (handy for scripting). Add `--print-cover` to also print the cover
letter.

---

## 4. Configuration

Set via environment / `.env` (left) or per-run CLI flags (right). CLI wins.

| Setting | Env var | CLI flag | Default |
|--------|---------|----------|---------|
| Provider | `CV_PROVIDER` | — | `auto` (`auto`\|`openai`\|`azure`) |
| Model / deployment | `CV_MODEL` | `--model` | `gpt-5.4` |
| API surface | `CV_API_MODE` | `--api-mode` | `chat` (`chat` \| `responses`) |
| LaTeX engine | `CV_LATEX_ENGINE` | `--engine` | `auto` (`auto`\|`tectonic`\|`pdflatex`) |
| Max output tokens | `CV_MAX_TOKENS` | `--max-tokens` | `16000` |
| Compile timeout (s) | `CV_COMPILE_TIMEOUT` | — | `180` |
| Skill file path | `CV_CLAUDE_MD` | `--claude-md` | `claude.md` |
| Photo path | `CV_PHOTO` | — | `DSC_9502 copy1.jpg` |
| Self-heal retries | `CV_SELF_HEAL_RETRIES` | `--no-self-heal` to disable | `2` |
| JD-analysis pass | `CV_ANALYZE_JD` | `--no-analyze` to disable | `1` (on) |
| Self-critique pass | `CV_SELF_CRITIQUE` | `--no-critique` to disable | `1` (on) |
| Target CV pages | `CV_TARGET_PAGES` | `--target-pages N` / `--no-page-fit` | `2` |
| Page-fit retries | `CV_PAGE_FIT_RETRIES` | — | `2` |
| About-Me word-fit | `CV_ABOUTME_WORDFIT` | `--no-wordfit` to disable | `1` (on) |
| Output base folder | `CV_OUTPUT_DIR` | `--out` | `applications` |
| Filename prefix | `CV_FILE_PREFIX` | — | `Yogaraja_Adithya_Somasundar` |
| Azure endpoint | `AZURE_OPENAI_API_BASE` | — | — |
| Azure API version | `AZURE_OPENAI_API_VERSION` | — | `2025-01-01-preview` |

**Changing the model id:** set `CV_MODEL` (or pass `--model your-exact-id`).
The placeholder is `gpt-5.4` — replace it with your real model id.

**Switching the API surface:** `chat` uses `chat.completions` and
`max_completion_tokens`; `responses` uses the newer Responses API
(`instructions` + `input` + `max_output_tokens`). `temperature` is never sent
(some current models reject it). Switch with `CV_API_MODE` or `--api-mode`.

**Self-healing compile:** if the LaTeX engine exits non-zero, the compiler log
is sent back to the model to fix the `.tex`, then it recompiles (up to
`CV_SELF_HEAL_RETRIES` times). Disable with `--no-self-heal`. On final failure
the broken `.tex` and the compiler log are saved to `outputs/` as
`FAILED_cv_*.tex` / `FAILED_cv_*.log` for inspection.

### Accuracy passes (improve quality; each is one extra model call)

All on by default. Turn them off for the cheapest/fastest run.

1. **JD analysis** (`--no-analyze`) — first extracts a tailoring brief from the
   JD (role type, exact keywords, which projects to use and in what order — i.e.
   `claude.md`'s Section 9 workflow), then feeds it into generation. Sharpens
   keyword/project selection.
2. **Self-critique** (`--no-critique`) — after generating, the model audits its
   own draft against `claude.md`'s rules (no invented skills, banned
   words/em-dashes, About-Me 64–66 words, role-line swapped, 65/35 projects, the
   fixed cover-letter structure) and revises once.
3. **Page-fit** (`--target-pages N`, `--no-page-fit`) — the model can't see
   layout, so if the compiled PDF isn't exactly `CV_TARGET_PAGES` pages, the tool
   tells it the actual count and asks it to tighten/expand, then recompiles (up
   to `CV_PAGE_FIT_RETRIES` rounds). Keeps the CV at the intended 2 pages.

Fastest single-call run (skips all three):

```bash
python cv_tailor.py sample_jd.txt --no-analyze --no-critique --no-page-fit
```

---

## 5. Web app (paste a JD → get your CV)

Start the local server and open it in your browser:

```bash
python server.py
# or:  uvicorn server:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000> — paste the job description, optionally paste your
own cover-letter text, and click **Generate CV**. You get a live PDF preview, a
download button, and the file is also saved to `applications/<month>/<Company>/`.
The web app generates the **CV only** (no AI cover letter); if you paste cover
text it is saved next to the CV as-is.

### API (same server)

```bash
# Web-app endpoint: CV only (+ optional your-own cover text)
curl -s -X POST http://127.0.0.1:8000/generate \
  -H "Content-Type: application/json" \
  -d '{"jd":"...","cover_text":null}'

# Full pipeline: CV + AI cover letter
curl -s -X POST http://127.0.0.1:8000/tailor \
  -H "Content-Type: application/json" -d '{"jd":"..."}'

# Just the compiled PDF as a file
curl -s -X POST http://127.0.0.1:8000/tailor/pdf \
  -H "Content-Type: application/json" -d '{"jd":"..."}' -o cv.pdf
```

Interactive docs: <http://127.0.0.1:8000/docs>. Health check: `GET /health`.
CLI equivalent of the web app: `python cv_tailor.py job.txt --no-cover`.

---

## 6. How it works (pipeline)

Every model call uses the entire `claude.md` as the `system` message. Steps A,
C and E are the optional accuracy passes.

1. **Read JD** — file arg, or stdin (paste/pipe).
2. **A. Analyze** *(optional)* — extract a tailoring brief from the JD (role
   type, keywords, project selection).
3. **B. Generate** — one call returns both artifacts wrapped in plain-text
   markers (markers, not JSON, because LaTeX is full of backslashes/braces):
   ```
   ===TEX===
   <full compilable LaTeX document>
   ===COVER===
   <cover letter text>
   ===END===
   ```
   The reply is parsed on these markers (tolerant of extra whitespace, stray
   text and accidental code fences).
4. **C. Self-critique** *(optional)* — audit + revise the draft against
   `claude.md`'s rules.
5. **D. Compile** — write the `.tex` to a temp dir, copy `DSC_9502 copy1.jpg`
   next to it, then run Tectonic (multi-pass internally) or `pdflatex` **twice**.
   On failure, self-heal and retry.
6. **E. Page-fit** *(optional)* — if the PDF isn't the target page count, adjust
   and recompile.
7. **Save** — `.tex`, `.pdf` and cover `.txt` into `outputs/` with a timestamp.

---

## 7. Troubleshooting

| Symptom | Fix |
|--------|-----|
| `OPENAI_API_KEY is not set` | Export it or add it to `.env`. |
| `Skill file not found: 'claude.md'` | Put `claude.md` next to the script (or set `--claude-md`). |
| `No LaTeX engine found` | Install Tectonic or TeX Live/MiKTeX (section 1b). |
| `photo ... not found` (warning) | Place `DSC_9502 copy1.jpg` next to the script; harmless otherwise. |
| `Could not find the ===TEX=== / ===COVER=== markers` | The model didn't follow the format; re-run. Check `claude.md` is intact. |
| Model returned no text / cut off | Raise `CV_MAX_TOKENS` (reasoning models need headroom). |
| Compile keeps failing | See `outputs/FAILED_cv_*.log`; fix the template in `claude.md`. |

No secrets are stored in code; the API key is only read from the environment.
