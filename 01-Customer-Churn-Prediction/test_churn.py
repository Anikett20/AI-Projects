import unittest

from fastapi.testclient import TestClient

from app import app
from dataset import FEATURES, prepare

client = TestClient(app)


class Checks(unittest.TestCase):
    def test_split(self):
        df = prepare()
        self.assertEqual(len(df), 3150)
        self.assertEqual(df.groupby(FEATURES).part.nunique().max(), 1)
        self.assertEqual(df.groupby("part").churn.nunique().tolist(), [2]*3)
        self.assertNotIn("churn", FEATURES)

    def test_dashboard_and_api(self):
        self.assertIn("Customer churn lab", client.get("/").text)
        example = client.get("/report").json()["example"]
        result = client.post("/predict", json=example).json()
        self.assertTrue(0 <= result["score"] <= 1)
        self.assertEqual(result["flag"], result["score"] >= 0.5)
        for bad in [{"churn": 1}, {"complains": 2}, {"seconds_of_use": -1}]:
            self.assertEqual(client.post("/predict", json=example | bad).status_code, 422)

    def test_saved_metrics(self):
        from train import evaluate
        from app import model
        df = prepare()
        self.assertEqual(evaluate(model, df[df.part == "test"]), client.get("/report").json()["test"])
