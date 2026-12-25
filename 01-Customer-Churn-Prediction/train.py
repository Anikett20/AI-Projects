import json
import sqlite3
from pathlib import Path

import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, confusion_matrix,
                             precision_recall_fscore_support)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from dataset import FEATURES, prepare


def evaluate(model, rows):
    scores = model.predict_proba(rows[FEATURES])[:, 1]
    flags = scores >= 0.5
    p, r, f, _ = precision_recall_fscore_support(
        rows.churn, flags, average="binary", zero_division=0)
    return dict(precision=float(p), recall=float(r), f1=float(f),
                ap=float(average_precision_score(rows.churn, scores)),
                matrix=confusion_matrix(rows.churn, flags).tolist())


def main():
    df = prepare()
    with sqlite3.connect("churn.sqlite") as db:
        df.to_sql("customers", db, index=False, if_exists="replace")
        db.row_factory = sqlite3.Row
        segments = [dict(row) for row in db.execute("""
            SELECT complains, count(*) AS customers, sum(churn) AS lost,
                   avg(churn) AS rate FROM customers WHERE part='train'
            GROUP BY complains ORDER BY complains
        """)]
    train = df[df.part == "train"]
    models = {
        "Logistic": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "Tree": DecisionTreeClassifier(max_depth=6, min_samples_leaf=5, random_state=42),
        "Forest": RandomForestClassifier(n_estimators=250, random_state=42),
    }
    validation = {}
    for name, model in models.items():
        model.fit(train[FEATURES], train.churn)
        validation[name] = evaluate(model, df[df.part == "validation"])
    winner = max(validation, key=lambda name: validation[name]["ap"])
    test = evaluate(models[winner], df[df.part == "test"])
    joblib.dump(models[winner], "model.joblib")
    report = dict(validation=validation, winner=winner, test=test, segments=segments,
                  splits=df.groupby("part").churn.agg(["size", "sum"]).to_dict("index"),
                  profiles=len(df.drop_duplicates(FEATURES)),
                  example=train[FEATURES].iloc[0].to_dict())
    Path("report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
