# Deploy ChairGuide on Vercel

ChairGuide uses a FastAPI backend and a Vite/React frontend. Deploy them as two Vercel projects from the same GitHub repository so the frontend can be served as static assets and the backend can run as a Python Function.

## 1. Deploy the backend

1. In Vercel, import the ChairGuide GitHub repository as a new project.
2. Set **Root Directory** to the repository root (the folder containing `pyproject.toml` and `requirements.txt`).
3. Let Vercel detect FastAPI/Python. The `pyproject.toml` entrypoint points to `backend.main:app`.
4. Add this environment variable, replacing the URL with the frontend's production URL after step 2:
   - `CHAIRGUIDE_CORS_ORIGINS=https://your-chairguide-web.vercel.app`
5. Optional integrations can be enabled with Vercel environment variables:
   - `NEBIUS_API_KEY`
   - `NEBIUS_BASE_URL` (defaults to the Nebius Token Factory URL)
   - `NEBIUS_MODEL` (defaults to the configured Nemotron model)
   - `TAVILY_API_KEY`
6. Deploy and note the backend URL. `/docs` should show the FastAPI docs.

## 2. Deploy the frontend

1. Import the same GitHub repository again as a second Vercel project.
2. Set **Root Directory** to `web` and let Vercel detect Vite.
3. Set the frontend environment variable:
   - `VITE_API_BASE=https://your-chairguide-api.vercel.app`
4. Deploy. If the frontend's final production URL differs from the URL used in step 1, update `CHAIRGUIDE_CORS_ORIGINS` on the backend and redeploy it.

`VITE_API_BASE` is embedded during the frontend build, so redeploy the frontend after changing it. Do not put Nebius or Tavily keys in frontend environment variables or in `VITE_*` variables. Store those only in the backend project's Vercel environment settings.

## Scope and limits

This deployment is for the web demo and request/response API. Vercel runs FastAPI as a serverless Function; it is not a continuously running 50 Hz wheelchair controller. The in-memory mobility ledger is not durable across function restarts or separate instances. Keep hardware control local and use persistent storage before treating the ledger as a record system.
