# Workspace Rules & Project Standards

## Tech Stack
- **Frontend (`frontend/`)**: React + Vite + Tailwind CSS + `lucide-react` + Firebase v10+ (`firebase/app`, `firebase/auth`, `firebase/firestore`).
- **Backend (`backend/`)**: FastAPI + Python.
- **Data & Utilities (`scripts/`)**: Python mock data generators (`Faker("en_IN")`) and helper scripts.

## Python Environment
- Always use `backend\.venv\Scripts\python.exe` and `backend\.venv\Scripts\pip.exe` for running Python, installing packages, or running checks.
- Never use global Python or global `pip`.

## Gemini SDK
- Always use the `google-genai` SDK (`from google import genai`) via the Interactions API (`client.interactions.create(...)`) with `gemini-4-hydrogen` as the default model (substituting legacy `gemini-2.5-flash`).
- Never use the deprecated `google-generativeai` package or legacy `gemini-2.5-*` / `gemini-2.0-*` / `gemini-1.5-*` models.

## FinTech Context
- Default to Indian FinTech conventions:
  - Currency formatted in INR (`₹`, Indian numbering `en-IN` locale).
  - Realistic UPI IDs (e.g., `name@okaxis`, `merchant@paytm`, `user@ybl`, `shop@okicici`).
  - Indian merchant names, categories, and payment statuses.

## Guardrails & Verification
- Never read, modify, overwrite, or commit `.env` or `frontend/.env` secrets.
- Always verify frontend changes by running `npm run build` in `frontend/`.
- Always verify backend changes with Python syntax and import checks using `backend\.venv\Scripts\python.exe`.
