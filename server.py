#!/usr/bin/env python3
"""
server.py — local web UI + API for the CV tailor.

  GET  /            -> web page: paste a JD, get the tailored CV + cover letter
                      (both PDF), then refine them with a chat box.
  POST /generate    -> JSON { company, pages, cv_pdf_base64, cover_pdf_base64, ... }
  POST /revise      -> apply a free-text change to the current CV/cover, recompile
  POST /tailor      -> JSON CV + cover (kept for the API)
  GET  /health      -> status

Run:
    python server.py        # then open http://127.0.0.1:8000
    # or:  uvicorn server:app --host 127.0.0.1 --port 8000

It reuses cv_tailor.run_pipeline / revise_pipeline — no logic duplicated here.
"""

from __future__ import annotations

import base64
import threading

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

import cv_tailor

app = FastAPI(title="CV Tailor", version="1.2.0",
              description="JD -> tailored CV + cover letter (PDF), with chat revisions.")


class GenerateRequest(BaseModel):
    jd: str = Field(..., description="The job-description text.")
    make_cover: bool = Field(True, description="Also generate a tailored cover letter.")
    role: str | None = Field(None, description="Role family hint: ai | da | mixed.")
    projects: list[str] | None = Field(None, description="Ordered CV project names.")
    cover_projects: list[str] | None = Field(None, description="Cover-letter Para-3 projects (max 2).")
    country: str | None = Field("germany", description="CV country format: germany | india.")
    target_pages: int | None = Field(None, description="Target CV page count (1 or 2).")
    language: str | None = Field("english", description="Output language: english | german.")


class ReviseRequest(BaseModel):
    instruction: str = Field(..., description="The change to apply, in plain English.")
    tex: str = Field(..., description="Current CV LaTeX.")
    cover: str | None = Field(None, description="Current cover-letter LaTeX (if any).")
    company: str | None = Field(None, description="Company (to save in the same folder).")
    keywords: list[dict] | None = Field(None, description="Keyword list to re-check (term/has).")


class SaveRequest(BaseModel):
    company: str = Field("Company", description="Company (folder name).")
    tex: str = Field(..., description="CV LaTeX to save.")
    cover: str | None = Field(None, description="Cover-letter LaTeX (if any).")
    cv_pdf_base64: str = Field(..., description="Compiled CV PDF, base64.")
    cover_pdf_base64: str | None = Field(None, description="Compiled cover PDF, base64.")


class TailorRequest(BaseModel):
    jd: str
    save: bool = True


def _b64(data: bytes | None) -> str | None:
    return base64.b64encode(data).decode("ascii") if data else None


def _result_json(result: cv_tailor.PipelineResult) -> dict:
    prefix = cv_tailor._safe_name(cv_tailor.CONFIG.get("file_prefix") or "CV", "CV")
    return {
        "company": result.company,
        "pages": result.pages,
        "cover_pages": result.cover_pages,
        "tex": result.tex,
        "cover": result.cover,
        "cv_pdf_base64": _b64(result.pdf_bytes),
        "cover_pdf_base64": _b64(result.cover_pdf_bytes),
        "cv_filename": f"{prefix}_CV.pdf",
        "cover_filename": f"{prefix}_Cover_Letter.pdf",
        "keywords": result.keywords,
        "saved": result.saved or {},
    }


# Serialize model-heavy pipelines: at 40-50 apps/day a single user does one at a
# time; serializing prevents overlapping runs from cascading Azure rate-limits.
_PIPELINE_LOCK = threading.BoundedSemaphore(1)


def _guard(fn, *args, **kw):
    if not _PIPELINE_LOCK.acquire(timeout=900):
        raise HTTPException(status_code=503,
                            detail="Server is busy with another generation. "
                                   "Wait for it to finish and try again.")
    try:
        return fn(*args, log_fn=lambda m: print(m, flush=True), **kw)
    except cv_tailor.CVToolError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail=f"Unexpected error: {exc}") from exc
    finally:
        _PIPELINE_LOCK.release()


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": cv_tailor.CONFIG["model"],
            "api_mode": cv_tailor.CONFIG["api_mode"], "engine": cv_tailor.CONFIG["engine"]}


@app.post("/generate")
def generate(req: GenerateRequest) -> JSONResponse:
    # save=False: nothing is written to disk until the user clicks Save.
    cfg = {"target_pages": req.target_pages} if req.target_pages in (1, 2) else None
    # NOTE: req.country ("germany"/"india") is captured; the India format will be
    # wired once its template is added to claude.md.
    result = _guard(cv_tailor.run_pipeline, req.jd, make_cover=req.make_cover, save=False,
                    role_hint=req.role, projects=(req.projects or None),
                    cover_projects=(req.cover_projects or None), want_keywords=True,
                    config=cfg, language=(req.language or "english"))
    return JSONResponse(_result_json(result))


@app.post("/revise")
def revise(req: ReviseRequest) -> JSONResponse:
    result = _guard(cv_tailor.revise_pipeline, req.tex, req.cover, req.instruction,
                    company=(req.company or "Company"), save=False,
                    keywords=(req.keywords or None))
    return JSONResponse(_result_json(result))


@app.post("/save")
def save_docs(req: SaveRequest) -> JSONResponse:
    """Write the approved CV (+ cover) to applications/<month>/<Company>/."""
    try:
        cv_pdf = base64.b64decode(req.cv_pdf_base64, validate=True)
        cover_pdf = (base64.b64decode(req.cover_pdf_base64, validate=True)
                     if req.cover_pdf_base64 else None)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not decode the PDF data: {exc}") from exc
    if not cv_pdf.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="The CV data is not a valid PDF; nothing was saved.")
    if cover_pdf is not None and not cover_pdf.startswith(b"%PDF"):
        cover_pdf = None  # skip a corrupt cover rather than fail the whole save
    company = (req.company or "").strip() or "Company"
    try:
        paths = cv_tailor.save_outputs(
            cv_tailor.CONFIG["output_dir"], req.tex, req.cover or "", cv_pdf,
            company=company, prefix=cv_tailor.CONFIG.get("file_prefix", "CV"),
            cover_pdf_bytes=cover_pdf, info=lambda m: print(m, flush=True))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Save failed: {exc}") from exc
    return JSONResponse({"saved": paths, "folder": paths.get("folder")})


@app.post("/tailor")
def tailor(req: TailorRequest) -> JSONResponse:
    result = _guard(cv_tailor.run_pipeline, req.jd, save=req.save)
    return JSONResponse(_result_json(result))


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return INDEX_HTML


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CV Tailor</title>
<style>
  :root { --navy:#1F4E79; --navy2:#2F6094; --ink:#222; --gray:#5B6470; --line:#dfe3ea; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;
         color:var(--ink); background:#f4f6f9; }
  header { background:var(--navy); color:#fff; padding:16px 24px; }
  header h1 { margin:0; font-size:19px; }
  header p { margin:3px 0 0; font-size:13px; opacity:.85; }
  .wrap { max-width:1680px; margin:16px auto; padding:0 16px; display:grid;
          grid-template-columns: 380px 1fr; gap:16px; align-items:start; }
  .wrap.collapsed { grid-template-columns: 1fr; }
  .wrap.collapsed #inputCol { display:none; }
  @media (max-width:920px){ .wrap, .wrap.collapsed { grid-template-columns:1fr; } }
  .card { background:#fff; border:1px solid var(--line); border-radius:10px; padding:16px; }
  label { font-weight:600; font-size:13px; display:block; margin:0 0 6px; }
  .hint { color:var(--gray); font-weight:400; font-size:12px; }
  textarea { width:100%; border:1px solid var(--line); border-radius:8px; padding:11px;
             font-family:ui-monospace,Consolas,Menlo,monospace; font-size:13px; resize:vertical; }
  #jd { min-height:360px; }
  .row { display:flex; align-items:center; gap:10px; margin-top:12px; flex-wrap:wrap; }
  button { background:var(--navy); color:#fff; border:0; border-radius:8px; padding:10px 18px;
           font-size:14px; font-weight:600; cursor:pointer; }
  button:hover { background:var(--navy2); }
  button:disabled { opacity:.55; cursor:default; }
  .check { font-size:13px; color:var(--ink); font-weight:500; display:flex; gap:6px; align-items:center; margin-top:12px; }
  .opts { margin-bottom:14px; display:flex; flex-direction:column; gap:8px; }
  .optrow { display:flex; align-items:center; gap:6px; }
  .optlabel { font-size:12px; font-weight:600; color:var(--gray); width:66px; }
  .opt { background:#eef2f7; color:var(--navy); padding:6px 12px; font-size:12.5px; font-weight:600; border-radius:8px; }
  .opt:hover { background:#e2e8f1; }
  .opt.active { background:var(--navy); color:#fff; }
  .psel { margin-top:14px; }
  .roles { display:flex; gap:6px; margin:6px 0 8px; }
  .role { background:#eef2f7; color:var(--navy); padding:7px 11px; font-size:12.5px; font-weight:600; border-radius:8px; }
  .role:hover { background:#e2e8f1; }
  .role.active { background:var(--navy); color:#fff; }
  .projlist { display:flex; flex-direction:column; gap:4px; }
  .prow { display:flex; align-items:center; gap:7px; background:#f7f9fb; border:1px solid var(--line);
          border-radius:7px; padding:5px 8px; font-size:12.5px; }
  .prow input[type=checkbox] { margin:0; flex:0 0 auto; }
  .prow .pname { flex:1; }
  .prow .mv { background:none; color:var(--gray); border:0; cursor:pointer; font-size:12px; padding:0 2px; font-weight:700; line-height:1; }
  .prow .mv:hover { color:var(--navy); }
  .covsel { margin-top:12px; }
  .covrow { display:flex; gap:6px; }
  .covrow select { flex:1; min-width:0; border:1px solid var(--line); border-radius:7px;
                   padding:7px; font-size:12px; background:#fff; color:var(--ink); }
  #status,#rstatus { font-size:13px; color:var(--gray); min-height:18px; }
  #status.err,#rstatus.err,#sstatus.err { color:#b3261e; }
  .savebtn { margin-left:auto; background:#127c3a; }
  .savebtn:hover { background:#0e6630; }
  #sstatus { font-size:12.5px; }
  .result { display:none; }
  .meta { display:flex; gap:10px; align-items:center; margin-bottom:10px; flex-wrap:wrap; }
  .pill { background:#eef2f7; color:var(--navy); border-radius:999px; padding:4px 11px; font-size:12px; font-weight:600; }
  .tabs { display:flex; gap:6px; margin-bottom:10px; }
  .tab { background:#eef2f7; color:var(--navy); border-radius:8px 8px 0 0; padding:8px 16px; cursor:pointer; font-size:13px; font-weight:600; }
  .tab.active { background:var(--navy); color:#fff; }
  .tab.disabled { opacity:.4; cursor:default; }
  iframe { width:100%; height:calc(100vh - 230px); min-height:560px;
           border:1px solid var(--line); border-radius:8px; background:#fff; }
  a.dl { text-decoration:none; }
  .ghost { background:#eef2f7; color:var(--navy); }
  .ghost:hover { background:#e2e8f1; }
  a.open { color:var(--navy); font-size:13px; font-weight:600; text-decoration:none; margin-right:14px; }
  a.open:hover { text-decoration:underline; }
  .pane { display:none; } .pane.active { display:block; }
  .kwhead { display:flex; align-items:center; gap:12px; margin-bottom:6px; }
  .kwbar { flex:1; height:12px; background:#e9edf3; border-radius:999px; overflow:hidden; }
  .kwfill { height:100%; background:#127c3a; width:0%; transition:width .4s; }
  .kwscore { font-weight:700; color:var(--navy); font-size:15px; white-space:nowrap; }
  .kwsec { margin-top:14px; }
  .kwlabel { font-size:12.5px; font-weight:600; color:var(--gray); margin-bottom:6px; }
  .chips { display:flex; flex-wrap:wrap; gap:6px; }
  .chip { font-size:12px; padding:4px 10px; border-radius:999px; font-weight:600; }
  .chip.present { background:#e3f4e8; color:#127c3a; }
  .chip.missing { background:#fdf1dc; color:#9a6a13; }
  .chip.gap { background:#eef0f3; color:#6b7280; }
  .panehead { display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; }
  .chat { margin-top:16px; border-top:1px solid var(--line); padding-top:14px; }
  .chat textarea { min-height:60px; }
  .log { margin-top:10px; font-size:12.5px; color:var(--ink); }
  .log div { padding:6px 10px; background:#f4f6f9; border-radius:6px; margin-bottom:6px; }
  .folder { font-family:ui-monospace,Consolas,monospace; font-size:11.5px; color:var(--gray); margin-top:10px; word-break:break-all; }
  .spinner { width:15px; height:15px; border:2px solid #cfd6e0; border-top-color:var(--navy);
             border-radius:50%; display:none; animation:spin .7s linear infinite; }
  @keyframes spin { to { transform:rotate(360deg);} }
</style>
</head>
<body>
<header>
  <h1>CV Tailor</h1>
  <p>Paste a job description &rarr; get your tailored CV + cover letter as PDFs, then refine them in the chat box.</p>
</header>
<div class="wrap">
  <div class="card" id="inputCol">
    <div class="opts">
      <div class="optrow">
        <span class="optlabel">Country</span>
        <button type="button" class="opt" data-country="india">India</button>
        <button type="button" class="opt active" data-country="germany">Germany</button>
      </div>
      <div class="optrow">
        <span class="optlabel">CV length</span>
        <button type="button" class="opt" data-pages="single">Single page</button>
        <button type="button" class="opt active" data-pages="double">Double page</button>
      </div>
      <div class="optrow">
        <span class="optlabel">Language</span>
        <button type="button" class="opt active" data-language="english">English</button>
        <button type="button" class="opt" data-language="german">German</button>
      </div>
    </div>
    <label for="jd">Job description <span class="hint">(required)</span></label>
    <textarea id="jd" placeholder="Paste the full job description here..."></textarea>
    <label class="check"><input type="checkbox" id="mkcover" checked> Also generate a cover letter</label>
    <div class="psel">
      <label>Projects <span class="hint">(optional &mdash; pick a role, then tick &amp; reorder)</span></label>
      <div class="roles">
        <button type="button" class="role" data-role="ai">AI Engineer</button>
        <button type="button" class="role" data-role="da">Data Analyst</button>
        <button type="button" class="role" data-role="mixed">Mixed</button>
      </div>
      <div id="projlist" class="projlist"></div>
      <div class="hint" id="projhint">No role chosen &mdash; the tool picks projects from the JD automatically.</div>
      <div class="covsel" id="covsel">
        <label>Cover letter &mdash; paragraph 3 projects <span class="hint">(optional, max 2; 1st gets most space)</span></label>
        <div class="covrow">
          <select id="covmain"><option value="">Main project (auto)</option></select>
          <select id="covsecond"><option value="">Second project (auto)</option></select>
        </div>
      </div>
    </div>
    <div class="row">
      <button id="go">Generate</button>
      <button id="clear" class="ghost">Clear</button>
      <div class="spinner" id="spin"></div>
      <span id="status"></span>
    </div>
  </div>

  <div class="card result" id="result">
    <div class="meta">
      <button id="toggle" class="ghost" title="Give the preview the full window">Hide input</button>
      <span class="pill" id="company">&mdash;</span>
      <span class="pill" id="pages">&mdash;</span>
      <span class="pill" id="cpages" style="display:none">&mdash;</span>
      <button id="save" class="savebtn">Save to folder</button>
      <span id="sstatus" class="hint"></span>
    </div>
    <div class="tabs">
      <div class="tab active" id="tabCv" data-pane="cv">CV</div>
      <div class="tab" id="tabCover" data-pane="cover">Cover letter</div>
      <div class="tab" id="tabKw" data-pane="kw">Keywords</div>
    </div>
    <div class="pane active" id="paneCv">
      <div class="panehead"><span class="hint">Tailored CV</span>
        <span><a class="open" id="cvOpen" target="_blank" rel="noopener">Open in new tab &#8599;</a><a class="dl" id="cvDl"><button>Download CV PDF</button></a></span></div>
      <iframe id="cvPreview" title="CV"></iframe>
    </div>
    <div class="pane" id="paneCover">
      <div class="panehead"><span class="hint">Cover letter</span>
        <span><a class="open" id="coverOpen" target="_blank" rel="noopener">Open in new tab &#8599;</a><a class="dl" id="coverDl"><button>Download cover PDF</button></a></span></div>
      <iframe id="coverPreview" title="Cover letter"></iframe>
    </div>
    <div class="pane" id="paneKw">
      <div class="kwhead">
        <div class="kwbar"><div class="kwfill" id="kwfill"></div></div>
        <span class="kwscore" id="kwscore">&mdash;</span>
      </div>
      <div id="kwsub" class="hint"></div>
      <div class="kwsec" id="kwsecPresent"><div class="kwlabel">&#9989; On your CV</div><div class="chips" id="kwPresent"></div></div>
      <div class="kwsec" id="kwsecMissing"><div class="kwlabel">&#9888; You have it &mdash; consider adding (use the chat box)</div><div class="chips" id="kwMissing"></div></div>
      <div class="kwsec" id="kwsecGap"><div class="kwlabel">&#9711; Gaps &mdash; the JD wants these but they are not in your background</div><div class="chips" id="kwGap"></div></div>
    </div>

    <div class="chat">
      <label for="chat">Make a change <span class="hint">(e.g. "shorten the About Me", "use a different second project", "make paragraph 3 of the cover letter more specific")</span></label>
      <textarea id="chat" placeholder="Tell me what to change..."></textarea>
      <div class="row">
        <button id="send">Apply change</button>
        <div class="spinner" id="rspin"></div>
        <span id="rstatus"></span>
      </div>
      <div class="log" id="log"></div>
    </div>
    <div class="folder" id="folder"></div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
let cur = { tex:null, cover:null, company:null, cvB64:null, coverB64:null, kw:null };

// ---- Role + project picker ----
const PROJECTS = [
  {id:'thesis', short:'Beyond Retrieval (Thesis, RAG)', name:'Beyond Retrieval: Optimizing Provenance and Faithfulness in Enterprise RAG (Thesis)', pools:['ai','mixed']},
  {id:'multiagent', short:'Multi-Agent Assistant for Smarter Analytics', name:'Multi-Agent Assistant for Smarter Analytics', pools:['ai','da','mixed']},
  {id:'blog', short:'Autonomous Blog Generation Agent', name:'Autonomous Blog Generation Agent', pools:['ai','mixed']},
  {id:'memory', short:'RAG with Long-Term Memory', name:'RAG with Long-Term Memory System', pools:['ai','mixed']},
  {id:'voice', short:'RAG AI Voice Assistant', name:'RAG AI Voice Assistant', pools:['ai','mixed']},
  {id:'cuneiform', short:'Cuneiform Detection (Faster R-CNN)', name:'Cuneiform Sign Detection and Classification using Faster R-CNN', pools:['ai','da','mixed']},
  {id:'realestate', short:'Real Estate Analysis (Price Valuation)', name:'Real Estate Analysis (Price Valuation / Appraisal)', pools:['da','mixed']},
  {id:'hiring', short:'Improve Your Hiring Chance', name:'Improve Your Hiring Chance For Data Science Related Roles', pools:['da','mixed']},
];
const ROLE_DEFAULT = {
  ai:    ['thesis','multiagent','blog','voice'],
  da:    ['realestate','hiring','multiagent','cuneiform'],
  mixed: ['thesis','multiagent','realestate','hiring'],
};
let selRole = null;

function selectRole(role){
  selRole = role;
  document.querySelectorAll('.role').forEach(b => b.classList.toggle('active', b.dataset.role===role));
  const pool = PROJECTS.filter(p => p.pools.includes(role));
  const defaults = ROLE_DEFAULT[role] || [];
  const ordered = [...defaults.map(id => pool.find(p => p.id===id)).filter(Boolean),
                   ...pool.filter(p => !defaults.includes(p.id))];
  const list = $('projlist'); list.innerHTML = '';
  ordered.forEach(p => {
    const checked = defaults.includes(p.id);
    const row = document.createElement('div');
    row.className = 'prow'; row.dataset.name = p.name;
    row.innerHTML = '<button class="mv" data-dir="-1" title="Move up">&#9650;</button>'
      + '<button class="mv" data-dir="1" title="Move down">&#9660;</button>'
      + '<input type="checkbox"' + (checked ? ' checked' : '') + '>'
      + '<span class="pname">' + p.short + '</span>';
    list.appendChild(row);
  });
  $('projhint').textContent = 'Tick the projects to include; reorder with the arrows (top = appears first).';
  fillCover(pool);
}

function resetRole(){
  selRole = null;
  document.querySelectorAll('.role').forEach(b => b.classList.remove('active'));
  $('projlist').innerHTML = '';
  $('projhint').textContent = 'No role chosen — the tool picks projects from the JD automatically.';
  fillCover(PROJECTS);
}

function fillCover(pool){
  ['covmain','covsecond'].forEach((id, idx) => {
    const sel = $(id), prev = sel.value;
    sel.innerHTML = '<option value="">' + (idx===0 ? 'Main project (auto)' : 'Second project (auto)') + '</option>';
    pool.forEach(p => {
      const o = document.createElement('option'); o.value = p.name; o.textContent = p.short;
      sel.appendChild(o);
    });
    if(prev && pool.some(p => p.name===prev)) sel.value = prev;
  });
}
function coverProjects(){
  const a = $('covmain').value, b = $('covsecond').value, out = [];
  if(a) out.push(a);
  if(b && b !== a) out.push(b);
  return out.length ? out : null;
}
function syncCoverVis(){ $('covsel').style.display = $('mkcover').checked ? 'block' : 'none'; }

function selectedProjects(){
  if(!selRole) return { role:null, projects:null };
  const names = [...document.querySelectorAll('#projlist .prow')]
    .filter(r => r.querySelector('input').checked).map(r => r.dataset.name);
  return { role: selRole, projects: names.length ? names : null };
}

document.querySelectorAll('.role').forEach(b => b.addEventListener('click', () => {
  if(selRole === b.dataset.role) resetRole(); else selectRole(b.dataset.role);
}));
$('projlist').addEventListener('click', e => {
  const btn = e.target.closest('.mv'); if(!btn) return;
  const row = btn.closest('.prow'); const dir = +btn.dataset.dir;
  if(dir < 0 && row.previousElementSibling) row.parentNode.insertBefore(row, row.previousElementSibling);
  if(dir > 0 && row.nextElementSibling) row.parentNode.insertBefore(row.nextElementSibling, row);
});
$('mkcover').addEventListener('change', syncCoverVis);
fillCover(PROJECTS); syncCoverVis();

// ---- Country + CV length + Language ----
let selCountry = 'germany', selPages = 'double', selLanguage = 'english';
function bindOpt(key, setter){
  document.querySelectorAll('.opt[data-'+key+']').forEach(b => b.addEventListener('click', () => {
    setter(b.dataset[key]);
    document.querySelectorAll('.opt[data-'+key+']').forEach(x => x.classList.toggle('active', x===b));
  }));
}
bindOpt('country', v => selCountry = v);
bindOpt('pages', v => selPages = v);
bindOpt('language', v => selLanguage = v);
function resetOpts(){
  selCountry = 'germany'; selPages = 'double'; selLanguage = 'english';
  document.querySelectorAll('.opt[data-country]').forEach(x => x.classList.toggle('active', x.dataset.country==='germany'));
  document.querySelectorAll('.opt[data-pages]').forEach(x => x.classList.toggle('active', x.dataset.pages==='double'));
  document.querySelectorAll('.opt[data-language]').forEach(x => x.classList.toggle('active', x.dataset.language==='english'));
}

function blobUrl(b64){
  if(!b64) return null;
  const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  return URL.createObjectURL(new Blob([bytes], {type:'application/pdf'}));
}
function setStatus(el, msg, err){ const s=$(el); s.textContent=msg||''; s.className=err?'err':''; }
function busy(btn, sp, on){ $(btn).disabled=on; $(sp).style.display=on?'inline-block':'none'; }
function showTab(which){
  for(const t of ['Cv','Cover','Kw']){
    $('tab'+t).classList.toggle('active', t.toLowerCase()===which);
    $('pane'+t).classList.toggle('active', t.toLowerCase()===which);
  }
}
function escapeHtml(s){ return String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function renderKeywords(kw){
  if(!kw || !kw.items || !kw.items.length){
    $('tabKw').classList.add('disabled');
    $('kwscore').textContent='—'; $('kwfill').style.width='0%'; $('kwsub').textContent='';
    ['kwPresent','kwMissing','kwGap'].forEach(id => $(id).innerHTML='');
    return;
  }
  $('tabKw').classList.remove('disabled');
  $('kwfill').style.width = kw.match_pct + '%';
  $('kwscore').textContent = kw.match_pct + '% match';
  $('kwsub').textContent = kw.present + ' of ' + kw.total + ' JD keywords appear on your CV.';
  const b = { present:[], missing_have:[], gap:[] };
  kw.items.forEach(it => { if(b[it.status]) b[it.status].push(it.term); });
  const fill = (id, arr, cls) => { $(id).innerHTML = arr.length
    ? arr.map(t => '<span class="chip '+cls+'">'+escapeHtml(t)+'</span>').join('')
    : '<span class="hint">none</span>'; };
  fill('kwPresent', b.present, 'present');
  fill('kwMissing', b.missing_have, 'missing');
  fill('kwGap', b.gap, 'gap');
  $('kwsecMissing').style.display = b.missing_have.length ? 'block' : 'none';
  $('kwsecGap').style.display = b.gap.length ? 'block' : 'none';
}
document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => {
  if(!t.classList.contains('disabled')) showTab(t.dataset.pane);
}));

function render(data){
  cur.tex = data.tex; cur.cover = data.cover; cur.company = data.company;
  cur.cvB64 = data.cv_pdf_base64; cur.coverB64 = data.cover_pdf_base64;
  $('company').textContent = data.company || 'CV';
  $('pages').textContent = (data.pages || '?') + ' pp CV';
  const cvUrl = blobUrl(data.cv_pdf_base64);
  $('cvPreview').src = cvUrl; $('cvOpen').href = cvUrl;
  $('cvDl').href = cvUrl; $('cvDl').download = data.cv_filename || 'CV.pdf';
  const coverUrl = blobUrl(data.cover_pdf_base64);
  const hasCover = !!coverUrl;
  $('tabCover').classList.toggle('disabled', !hasCover);
  $('cpages').style.display = hasCover ? 'inline-block' : 'none';
  if(hasCover){
    $('cpages').textContent = (data.cover_pages || 1) + ' pp cover';
    $('coverPreview').src = coverUrl; $('coverOpen').href = coverUrl;
    $('coverDl').href = coverUrl; $('coverDl').download = data.cover_filename || 'Cover_Letter.pdf';
  } else { showTab('cv'); }
  cur.kw = data.keywords || null;
  renderKeywords(cur.kw);
  // not saved yet — clear any previous save state
  $('sstatus').textContent = ''; $('sstatus').className = 'hint';
  $('save').disabled = false; $('folder').textContent = '';
  $('result').style.display='block';
}

async function call(url, body){
  const res = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  const data = await res.json();
  if(!res.ok) throw new Error(data.detail || ('HTTP '+res.status));
  return data;
}

async function generate(){
  const jd = $('jd').value.trim();
  if(!jd){ setStatus('status','Paste a job description first.', true); return; }
  setStatus('status', 'Tailoring your CV' + ($('mkcover').checked ? ' + cover letter' : '') + ' — this takes ~1-3 minutes...');
  busy('go','spin',true);
  try {
    const sel = selectedProjects();
    const data = await call('/generate', { jd, make_cover: $('mkcover').checked,
      role: sel.role, projects: sel.projects, cover_projects: coverProjects(),
      country: selCountry, target_pages: selPages === 'single' ? 1 : 2, language: selLanguage });
    render(data); $('log').innerHTML=''; showTab('cv');
    setStatus('status', 'Done — review the tabs, refine with the chat box, then click "Save to folder".');
  } catch(e){ setStatus('status', 'Error: ' + e.message, true); }
  finally { busy('go','spin',false); }
}

async function revise(){
  const instruction = $('chat').value.trim();
  if(!instruction){ setStatus('rstatus','Type a change first.', true); return; }
  if(!cur.tex){ setStatus('rstatus','Generate a CV first.', true); return; }
  setStatus('rstatus', 'Applying your change — ~1-2 minutes...');
  busy('send','rspin',true);
  try {
    const kwList = cur.kw && cur.kw.items ? cur.kw.items.map(i => ({ term:i.term, has:i.has })) : null;
    const data = await call('/revise', { instruction, tex: cur.tex, cover: cur.cover, company: cur.company, keywords: kwList });
    render(data);
    const entry = document.createElement('div'); entry.textContent = '✓ ' + instruction;
    $('log').prepend(entry);
    $('chat').value=''; setStatus('rstatus','Applied.');
  } catch(e){ setStatus('rstatus', 'Error: ' + e.message, true); }
  finally { busy('send','rspin',false); }
}

async function saveDocs(){
  if(!cur.tex){ return; }
  $('save').disabled = true;
  $('sstatus').textContent = 'Saving...'; $('sstatus').className = 'hint';
  try {
    const data = await call('/save', { company: cur.company, tex: cur.tex, cover: cur.cover,
      cv_pdf_base64: cur.cvB64, cover_pdf_base64: cur.coverB64 });
    $('sstatus').textContent = 'Saved ✓';
    $('folder').textContent = data.folder ? ('Saved to: ' + data.folder) : '';
  } catch(e){ $('sstatus').textContent = 'Error: ' + e.message; $('sstatus').className = 'hint err'; }
  finally { $('save').disabled = false; }
}

function clearAll(){
  if(cur.tex && !confirm('Clear the current CV/cover letter and the job description?')) return;
  $('jd').value = ''; $('chat').value = '';
  try { localStorage.removeItem('cvtailor_jd'); } catch(e) {}
  $('cvPreview').src = 'about:blank'; $('coverPreview').src = 'about:blank';
  $('log').innerHTML = ''; $('folder').textContent = '';
  $('result').style.display = 'none';
  setStatus('status',''); setStatus('rstatus',''); $('sstatus').textContent = '';
  cur = { tex:null, cover:null, company:null, cvB64:null, coverB64:null };
  resetRole(); resetOpts();
  $('covmain').value = ''; $('covsecond').value = '';
  document.querySelector('.wrap').classList.remove('collapsed');
  $('toggle').textContent = 'Hide input';
  $('jd').focus();
}

$('go').addEventListener('click', generate);
$('send').addEventListener('click', revise);
$('save').addEventListener('click', saveDocs);
$('clear').addEventListener('click', clearAll);
$('toggle').addEventListener('click', () => {
  const w = document.querySelector('.wrap');
  const hidden = w.classList.toggle('collapsed');
  $('toggle').textContent = hidden ? 'Show input' : 'Hide input';
});
$('jd').addEventListener('keydown', e => { if((e.ctrlKey||e.metaKey) && e.key==='Enter') generate(); });
$('chat').addEventListener('keydown', e => { if((e.ctrlKey||e.metaKey) && e.key==='Enter') revise(); });

// Remember the pasted JD across refreshes
try {
  $('jd').value = localStorage.getItem('cvtailor_jd') || '';
  $('jd').addEventListener('input', () => localStorage.setItem('cvtailor_jd', $('jd').value));
} catch(e) {}
</script>
</body>
</html>
"""


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
