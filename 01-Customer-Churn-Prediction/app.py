import json
from pathlib import Path

import joblib
import pandas as pd
from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt

from dataset import FEATURES

app = FastAPI(title="Churn lab")
model = joblib.load("model.joblib")


class Customer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    call_failure: NonNegativeInt
    complains: int = Field(ge=0, le=1)
    subscription_length: NonNegativeInt
    charge_amount: int = Field(ge=0, le=9)
    seconds_of_use: NonNegativeInt
    frequency_of_use: NonNegativeInt
    frequency_of_sms: NonNegativeInt
    distinct_called_numbers: NonNegativeInt
    tariff_plan: int = Field(ge=1, le=2)


@app.get("/")
def dashboard():
    return FileResponse("index.html")


@app.get("/report")
def report():
    return json.loads(Path("report.json").read_text())


@app.post("/predict")
def predict(customer: Customer):
    frame = pd.DataFrame([customer.model_dump()], columns=FEATURES)
    score = float(model.predict_proba(frame)[0, 1])
    return {"score": score, "flag": score >= 0.5}
