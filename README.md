# Contract Risk Analyzer

This guide explains how to run the application locally on a Windows PC after
cloning the repository.

## Requirements

Install these before continuing:

- Git
- Python 3.11
- Node.js 22 LTS (with npm)

The Legal-BERT model files are included in the repository. You do not need to
download the model separately.

## 1. Clone the repository

Open PowerShell and run:

```powershell
git clone https://github.com/Honorable-Fool/contract-risk-analyzer-system.git
cd contract-risk-analyzer-system
```

Keep this PowerShell window open. The commands below assume you are in the
repository folder.

## 2. Install backend dependencies

In the same PowerShell window:

```powershell
cd .\backend
py -3.11 -m venv .\venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m spacy download en_core_web_sm
```

The first install can take a while, especially while PyTorch and the NLP
packages are being installed.

## 3. Start the backend

Still in the `backend` folder, start the API:

```powershell
.\venv\Scripts\python.exe -m uvicorn app:app --reload --port 8000
```

Leave this window running. Check the API at:

- Health check: <http://localhost:8000/health>
- API documentation: <http://localhost:8000/docs>

The health response should report `"status": "ok"` and `"model_loaded": true`.

## 4. Install and start the frontend

Open a second PowerShell window and change to the cloned repository's
`frontend` folder. Replace the example path with the folder where you cloned
the repository:

```powershell
cd C:\path\to\contract-risk-analyzer-system\frontend
npm install
npm run dev
```

Leave this window running and open <http://localhost:5173> in your browser.
The frontend's development server forwards API requests to the local backend.

## Stopping the application

In each PowerShell window, press `Ctrl+C`.

## Optional: run backend tests

In a PowerShell window, change to the repository's `backend` folder and run:

```powershell
.\venv\Scripts\python.exe -m pytest tests -v
```

## Local files, accounts, and email

- The app creates its SQLite database and contract storage locally. These
  files are excluded from Git, so cloning on another PC starts with a fresh
  local database; accounts and uploaded contracts are not transferred.
- Do not commit `.env` files or secrets. The optional settings template is
  [`backend/.env.example`](backend/.env.example). Email is optional for local
  development; without SMTP settings, verification or reset links are printed
  in the backend window.
- The contract encryption key is generated locally for development. Back it
  up securely if you need to preserve access to encrypted contracts; without
  the original key, those files cannot be decrypted.

## Troubleshooting

- If `py -3.11` is not recognized, install Python 3.11 and enable the Python
  launcher during installation.
- If `npm` is not recognized, install Node.js and reopen PowerShell.
- If the health check says the model is not loaded, confirm the model files
  exist under `backend\models\legal-bert` and that the backend was started
  from the `backend` folder.
