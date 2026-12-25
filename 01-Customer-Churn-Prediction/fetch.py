from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
from io import BytesIO

path = Path("data/churn.csv")
path.parent.mkdir(exist_ok=True)
if not path.exists():
    with urlopen("https://archive.ics.uci.edu/static/public/563/iranian+churn+dataset.zip", timeout=45) as response:
        raw = ZipFile(BytesIO(response.read())).read("Customer Churn.csv")
    path.write_bytes(raw)
