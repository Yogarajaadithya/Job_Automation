# Real Estate Analysis & Price Valuation Appraisal

## Verified Stack

Only the stack that is explicitly imported or used in the repository:

- Python: `pandas`, `scikit-learn`, `xgboost`, `matplotlib`, `geopy`, `requests`
- R: `tidyverse` 2.0.0, `ggplot2` 3.5.1, `leaflet`, `leaflet.extras`, `corrplot` 0.95, `ggcorrplot`, `pastecs`, `summarytools`, `data.table`

Evidence:

- [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L7)
- [rental_preprocessing_reduction.R](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\rental_preprocessing_reduction.R#L1)
- [rental_restructure_forML.R](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\rental_restructure_forML.R#L1)
- [rental_stratified.R](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\rental_stratified.R#L1)
- [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L11)
- [report.html](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.html#L135)

## Quantifiable Facts

| metric | exact value | file/line where found | confidence |
|---|---:|---|---|
| Stratified Zillow sample shape | 260,451 rows x 30 columns | [report.html](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.html#L181) | High |
| Duplicate rows in rendered summary | 0 | [report.html](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.html#L181) | High |
| Year-built map sample fraction | 0.005 | [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L98) | High |
| Expensive-property threshold | taxvaluedollarcnt >= 5,000,000 | [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L137) | High |
| Air-conditioning map sample fraction | 0.05 | [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L162) and [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L194) | High |
| Train/test split | test_size = 0.20 | [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L191) | High |
| XGBoost hyperparameters | objective = reg:squarederror; n_estimators = 1000; learning_rate = 0.05; enable_categorical = True | [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L198) | High |
| Test-set R² | 0.8257787227630615 | [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L211) | High |
| Model input width after drops | 20 predictors from a 30-column frame | [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L51), [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L106), [report.html](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.html#L181) | Med |
| Top feature importance score | regionidzip = 8714.0 F-score; landtaxvaluedollarcnt = 5614.0; structuretaxvaluedollarcnt = 5082.0 | [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L216) | Med |
| Geofind radius filter | place_distance <= radius | [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L38) | High |
| Geofind sample coordinates | 52.50017195775029, 13.317122214370833 | [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L47) and [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L48) | High |
| Raw stratified CSV size | 34,862,397 bytes | repository file inspection of [data/stratified_properties_2016.csv](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\data\stratified_properties_2016.csv) | High |

## Candidate CV Bullets

1. 260,451-row Zillow preprocessing pipeline: I built an R cleaning and stratified-sampling workflow that standardized the dataset, wrote the analysis-ready CSV, and preserved a 30-column frame; outcome: the rendered summary shows 260,451 rows and 0 duplicates. Evidence: [rental_restructure_forML.R](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\rental_restructure_forML.R#L38), [report.html](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.html#L181)

2. 3 Leaflet map views and 2 correlation plots: I designed a Quarto EDA report with numeric correlation, categorical correlation, year-built mapping, a >5,000,000 property map, and air-conditioning map views; outcome: the report renders as an interactive HTML analysis with those visual blocks. Evidence: [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L61), [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L81), [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L98), [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L137), [report.qmd](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.qmd#L162)

3. 80/20 XGBoost price model with 1,000 trees: I trained an XGBoost regressor on the Zillow sample using a reproducible 80/20 split, `n_estimators = 1000`, and `learning_rate = 0.05` with categorical support; outcome: the held-out test set achieved an exact $R^2$ of 0.8257787227630615. Evidence: [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L191), [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L198), [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L211)

4. 20-predictor modeling frame: I reduced the model input by dropping 9 low-value columns from a 30-column dataframe and converting object fields to categorical types before training; outcome: the final model ran on 20 predictors instead of the raw 30-column shape. Evidence: [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L51), [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L106), [report.html](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\report.html#L181)

5. 8,714-score feature ranking: I interpreted the XGBoost model with feature importance and surfaced the main drivers of valuation; outcome: regionidzip led the ranking at 8,714 F-score, ahead of landtaxvaluedollarcnt at 5,614 and structuretaxvaluedollarcnt at 5,082. Evidence: [predict_price.ipynb](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\predict_price.ipynb#L216)

6. Radius-based nearby-places helper: I built a Python geolocation utility around Nominatim, GoogleV3, geodesic distance, and a radius filter; outcome: it reverse-geocodes a sample point at 52.50017195775029, 13.317122214370833 and only prints places within the requested radius. Evidence: [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L7), [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L8), [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L9), [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L38), [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L47), [geofind.py](d:\Projects\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\-Real-Estate-Analysis-Price-Valuation-Appraisal--main\code\geofind.py#L48)

## What I Could Not Verify

- No `requirements.txt`, `environment.yml`, or `pyproject.toml` exists here, so Python package versions are not pinned in the repo.
- No `.git` metadata is available in this checkout, so commit history and personal authorship cannot be verified from Git.
- No saved RMSE, MAE, MAPE, precision, recall, or F1 artifacts were found; the only persisted model metric is $R^2$.
- No scheduler, DAG, or cron code was found.
- `reduced_properties_2016.csv` and `stratified_properties_2016v2.csv` are referenced by code but are not present in the checked `data/` folder.
- No dataset source metadata or date range is recorded in the repo beyond the Zillow file names and README description.

## Suggested Improvements

- Save RMSE and MAE beside $R^2$ on the held-out set.
- Export row counts after each preprocessing step so the record loss at each filter is explicit.
- Persist feature importance to CSV so the top drivers can be cited without relying on the chart image.
- Add a pinned environment file for Python and R dependencies.
- Add a baseline comparison, such as a median-price or linear model, so the XGBoost lift is measurable.