import hashlib
from pathlib import Path

import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

FEATURES = ["call_failure", "complains", "subscription_length", "charge_amount",
            "seconds_of_use", "frequency_of_use", "frequency_of_sms",
            "distinct_called_numbers", "tariff_plan"]


def prepare():
    path = Path("data/churn.csv")
    expected = "90d5fb6bd1630cd4de4b4d28fcf8b4cb92a8f6ab7484605b0799d47386f7dbe1"
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError("Source changed. Review schema and splits before training.")
    df = pd.read_csv(path)
    df.columns = ["_".join(c.lower().split()) for c in df.columns]
    df = df[FEATURES + ["churn"]].copy()
    groups = df.groupby(FEATURES).ngroup()
    folds = StratifiedGroupKFold(5, shuffle=True, random_state=42)
    df["part"] = "train"
    for name, (_, rows) in zip(["test", "validation"], folds.split(df, df.churn, groups)):
        df.loc[rows, "part"] = name
    return df
