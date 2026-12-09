# Website Sessions Dashboard

This Streamlit dashboard shows how website traffic changes over time and how often sessions include a purchase. Filter by date and device to explore daily traffic, browser usage, and purchase rates.

## Run locally

Open PowerShell in the project folder containing `requirements.txt`. For first-time setup, use Python 3.10 or later and run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

To start the dashboard, run:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local URL printed in PowerShell if the dashboard does not open automatically. Press `Ctrl+C` in the terminal to stop it.
