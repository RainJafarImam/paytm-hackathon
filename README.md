# Paytm FinTech Hackathon Starter

Full-stack hackathon starter template with a **FastAPI + Google GenAI** backend, a **React + Vite + Tailwind CSS + Firebase** frontend, and an **Indian FinTech (`en_IN`) mock UPI transaction generator**.

## Project Structure

- `backend/` — FastAPI app (`main.py`), Gemini AI helper (`ai_service.py`), dependencies (`requirements.txt`), and preconfigured Python `.venv`.
- `frontend/` — React + Vite + Tailwind CSS dashboard (`src/App.jsx`), Firebase client (`src/firebase.js`), and `lucide-react` icons.
- `scripts/` — Mock Indian UPI transaction generator (`generate_mock_data.py` → `sample_transactions.json`).
- `pitch/` — Hackathon pitch deck / notes.
- `.env` — Root environment variables (e.g. `GEMINI_API_KEY`).

## Prerequisites

- Python virtual environment already set up at `backend\.venv\Scripts\python.exe`
- Node.js & npm installed for `frontend/`
- `GEMINI_API_KEY` configured in the root `.env`

## 1. Start the Backend (FastAPI)

Run from the repository root (`D:\paytm-hackathon`):

```powershell
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Health check endpoint: `http://127.0.0.1:8000/health`

## 2. Start the Frontend (Vite + React)

Open a new terminal in `frontend/`:

```powershell
cd frontend
npm run dev
```

To create a production build:

```powershell
cd frontend
npm run build
```

## 3. Generate Mock UPI Transactions

Run from the repository root:

```powershell
backend\.venv\Scripts\python.exe scripts\generate_mock_data.py
```

This writes 50 sample Indian UPI/merchant transactions to `scripts/sample_transactions.json`.

## 4. Deploy Frontend to Firebase Hosting

1. Update `frontend/src/firebase.js` with your Firebase project configuration.
2. Install the Firebase CLI (if not already installed) and sign in:

```powershell
npm install -g firebase-tools
firebase login
```

3. Initialize Firebase Hosting from the repository root (set the public directory to `frontend/dist` and configure as a single-page app):

```powershell
firebase init hosting
```

4. Build the frontend and deploy:

```powershell
cd frontend
npm run build
cd ..
firebase deploy --only hosting
```
