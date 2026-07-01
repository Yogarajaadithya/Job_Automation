# Project Audit: Improve Your Hiring Chance For Data Science Related Roles

## Verified Stack

Only the libraries and tools actually imported or used in the repo are listed here.

- R / Quarto
- `ggplot2`
- `gt`
- `gtExtras`
- `maps`
- `tidygeocoder`
- `tidyverse`
- `readr`
- `stringr`
- `jsonlite`
- `dbplyr`
- `DBI`
- `ggrepel`
- `knitr`
- `scales`
- `DT`
- `RPostgres`
- Python
- `openai`
- `pandas`
- `ast`
- Apache Airflow
- `DAG`
- `BashOperator`
- `chain`

Evidence:
- [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L33)
- [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L52)
- [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L331)
- [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L381)
- [scripts/fill_domain.py](scripts/fill_domain.py#L1)
- [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L1)

No `requirements.txt`, `environment.yml`, or `pyproject.toml` were present, so versions are not pinned in the repo.

## Quantifiable Facts

| metric | exact value | file/line where found | confidence |
|---|---:|---|---|
| `jobpostings` warehouse table shape | 19,908 rows x 14 variables | [scripts/report_3nf.html](scripts/report_3nf.html#L7840) and [scripts/report_3nf.html](scripts/report_3nf.html#L7859) | High |
| `skills_table` rows | 220 | [scripts/report_3nf.html](scripts/report_3nf.html#L7863) | High |
| `skill_categories` rows | 220 | [scripts/report_3nf.html](scripts/report_3nf.html#L7867) | High |
| `job_skill_mapping` rows | 116,735 | [scripts/report_3nf.html](scripts/report_3nf.html#L7871) | High |
| Airflow DAG tasks | 4 tasks | [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L31), [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L36), [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L41), [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L47) | High |
| Airflow schedule | None | [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L25) | High |
| Company-domain enrichment target | top 256 companies | [scripts/fill_domain.py](scripts/fill_domain.py#L52) | High |
| Company-domain batch size | 10 | [scripts/fill_domain.py](scripts/fill_domain.py#L58) | High |
| Report outputs saved | 5 PNG charts | [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L128), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L214), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L240), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L318), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L410) | High |
| Business questions answered | 5 | [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L101), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L235), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L345), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L369), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L443) | High |
| Remote vs on-site comparison matrix | 9 job titles x 6 states | [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L483), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L484), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L485), [scripts/report_3nf.html](scripts/report_3nf.html#L16375) | High |

## Candidate CV Bullets

1. 19,908 job postings were too flat to analyze by skill, so I built a 4-table Postgres warehouse with 220 skills, 220 skill-category rows, and 116,735 job-skill links; outcome: the analysis could query skills, categories, and salaries directly from normalized tables. Evidence: [scripts/report_3nf.html](scripts/report_3nf.html#L7840), [scripts/report_3nf.html](scripts/report_3nf.html#L7859), [scripts/report_3nf.html](scripts/report_3nf.html#L7863), [scripts/report_3nf.html](scripts/report_3nf.html#L7871)
2. 5 business questions needed a reproducible reporting layer, so I built a Quarto pipeline that pulls from Postgres and saves 5 chart artifacts; outcome: the project ships as a self-contained HTML report with reusable visual outputs. Evidence: [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L101), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L128), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L214), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L240), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L318), [scripts/report_3nf.qmd](scripts/report_3nf.qmd#L410)
3. 4 manual ETL steps needed orchestration, so I built an Airflow DAG that chains clean_data -> fill_domain -> merge_push -> quarto_html_report with no scheduled cron; outcome: the pipeline can be run on demand end to end. Evidence: [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L25), [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L31), [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L36), [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L41), [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L47), [dags/dsjobs_dag.py](dags/dsjobs_dag.py#L53)
4. 256 high-frequency companies needed industry labels, so I built a Python/OpenAI enrichment step that processes them in batches of 10 and writes company_domain.csv; outcome: the jobs table can be joined to an industry dimension instead of leaving industry missing. Evidence: [scripts/fill_domain.py](scripts/fill_domain.py#L52), [scripts/fill_domain.py](scripts/fill_domain.py#L58), [scripts/fill_domain.py](scripts/fill_domain.py#L74)
5. 9 job titles across 6 states needed a remote-vs-onsite salary comparison, so I computed state-level deltas for full-time roles; outcome: Data Scientist remote pay was 2% lower in California, 18% higher in Florida, 2% lower in Georgia, 15% higher in Illinois, 11% lower in New York, and 8% higher in Texas. Evidence: [scripts/report_3nf.html](scripts/report_3nf.html#L16375), [scripts/report_3nf.html](scripts/report_3nf.html#L16416)

## What I Could Not Verify

- Raw input CSVs and derived CSV outputs were not present in the workspace.
- Notebook files were not present; the repo contains Quarto `.qmd` files and rendered `.html` output instead.
- Pinned dependency versions were not present because no `requirements.txt`, `environment.yml`, or `pyproject.toml` exists.
- Git history and commit ownership could not be verified because the workspace is not a git repository.
- Model training or evaluation metrics were not found.
- Exact top-20 skill counts and city salary medians were not stored as saved tables in the workspace.

## Suggested Improvements To Make The Numbers Stronger

- Save every summary table as CSV or Parquet, especially top skills, median salary by role, city salary summaries, and remote-vs-onsite deltas.
- Add a small metrics file after each ETL stage with before/after row counts, null counts, and duplicate counts.
- Add `renv.lock` or a Python dependency file so package versions are pinned and resume claims are easier to defend.
- Log Airflow task runtimes and end-to-end runtime so the pipeline has operational performance metrics.