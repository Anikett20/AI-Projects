# Customer churn prediction and analytics

Learn in order. Inspect UCI data, build a baseline, compare trees on validation data, evaluate once on held-out customers, then serve predictions locally.

## Run on Windows

From PowerShell, use the existing environment and trained model.

    Set-Location 'E:\AI Projects\01-Customer-Churn-Prediction'
    .\start.cmd

Open http://127.0.0.1:8765/ and press Estimate risk. Change complaint history and try again. Ctrl+C stops the server. Only load locally trained joblib files.

In another PowerShell window in the same directory, try the JSON API or browse /docs.

    $url = 'http://127.0.0.1:8765'
    $body = (Invoke-RestMethod "$url/report").example | ConvertTo-Json
    Invoke-RestMethod "$url/predict" -Method Post -ContentType application/json -Body $body

## Reproduce from scratch

Use uv and Python 3.14 (tested with 3.14.6). Skip venv creation if .venv already exists. Stop the server before retraining. Training regenerates the SQLite customers table, report and model.

    New-Item -ItemType Directory -Force .cache
    $env:UV_CACHE_DIR="$PWD\.cache"
    $env:TEMP=$env:TMP="$PWD\.cache"
    uv venv --python 3.14
    uv pip install -r requirements.txt
    .\.venv\Scripts\python fetch.py
    .\.venv\Scripts\python train.py
    .\.venv\Scripts\python -m unittest -v

The original environment used uv pip install pandas scikit-learn fastapi uvicorn httpx and uv pip freeze. Optional browser smoke test with Edge and the server running in another terminal, using the cache settings above

    uv run --no-project --with playwright==1.66.1 python browser_check.py

## Interview walkthrough

1. Inspect data/churn.csv. [Iranian Churn (2020), UCI Machine Learning Repository](https://doi.org/10.24432/C5JW3Z), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Source and field definitions](https://archive.ics.uci.edu/dataset/563/iranian%2Bchurn%2Bdataset). fetch.py downloads the original CSV. dataset.py checks its hash, normalizes headers and selects nine fields. Months 1–9 predict churn at month 12. Exclude status as a potential proxy, customer value because its calculation is unclear, and age fields to minimize demographic inputs.
2. Trace the split. The 3,150 records contain 2,785 unique input profiles. StratifiedGroupKFold with seed 42 keeps equal profiles together, reserving folds one and two for test and validation. Remaining training rows total 1,892 (298 churners), validation 627 (98), test 631 (99). There is no customer ID to rule out related records with different inputs.
3. Read train.py. Inspect churn.sqlite with this query and compare the counts to the dashboard.

       SELECT complains, COUNT(*), SUM(churn), AVG(churn)
       FROM customers WHERE part='train' GROUP BY complains;

   Churn was 125/149 with complaints and 173/1743 without. A complaint may signal existing dissatisfaction. Changing a database field would not establish that an intervention works.
4. Compare the models. Scaling is fitted only on training rows inside the logistic pipeline. Trees learn nonlinear splits. The forest averages 250 trees. Choose by validation average precision (AP, the stepwise PR-AUC summary), then evaluate the unchanged winner on test. All flags use a fixed 0.50 threshold.

| Model | Precision | Recall | F1 | AP |
|---|---:|---:|---:|---:|
| Logistic validation | .894 | .429 | .579 | .782 |
| Tree validation | .919 | .582 | .713 | .750 |
| Forest validation | .905 | .684 | .779 | .916 |
| Forest test | .768 | .636 | .696 | .844 |

5. Explain the decision. Of 82 test alerts, 63 were true positives (precision). The model found 63 of 99 churners (recall), missed 36 and correctly cleared 513. F1 is the harmonic mean of precision and recall. Predicting everyone stays would achieve 84.3% accuracy while missing every churner. AP measures ranking across thresholds. The tree beats logistic on F1 yet trails on AP. See report.json for full precision and confusion matrices ordered [[TN, FP], [FN, TP]].
6. Follow the browser form through app.py to predict_proba. Scores are uncalibrated. One operator and one random split give limited evidence about future performance. Collect dated cohorts, check subgroup errors, calibrate on development folds and select an outreach threshold using contact cost and capacity. Reserve fresh data for future final evaluation.

## Packaging later

Docker CLI was present but Docker Desktop's Linux engine was unavailable. Once running, use a Python 3.14 slim image, install requirements.txt, copy only source and verified CSV, train inside Linux and launch uvicorn app:app --host 0.0.0.0 --port 8765 inside the container. Publish only to 127.0.0.1:8765 on the host. Exclude Windows .venv, .cache and .git from build context. Container execution remains untested.

## Local verification

All three unittest checks passed for split integrity, dashboard/API validation and saved test metrics. Starlette warned that its httpx TestClient integration is deprecated. Recheck compatibility before upgrading. Started start.cmd and exercised /report and /predict in PowerShell. Headless Microsoft Edge rendered all four model rows and submitted the example twice, matching API scores of 1.4% and 87.6% when complaints changed from 0 to 1. This comparison illustrates model sensitivity only.
