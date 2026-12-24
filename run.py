"""
One-command launcher: python run.py
Starts the unified ChairGuide web application and FastAPI backend on one port (http://localhost:8000).
"""
import os

import uvicorn

if __name__ == "__main__":
    # Local only by default. Set CHAIRGUIDE_HOST=0.0.0.0 to accept connections from other machines.
    host = os.getenv("CHAIRGUIDE_HOST", "127.0.0.1")
    print("=" * 70)
    print("  ChairGuide — AI Wheelchair Assistant")
    print("  Unified Web App and API Server: http://localhost:8000")
    print("  Interactive OpenAPI Docs     : http://localhost:8000/docs")
    print("=" * 70)
    uvicorn.run("backend.main:app", host=host, port=8000, reload=False)
