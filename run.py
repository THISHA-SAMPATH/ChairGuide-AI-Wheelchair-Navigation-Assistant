"""
One-command launcher: python run.py
Starts the unified ChairGuide web application and FastAPI backend on one port (http://localhost:8000).
"""
import os

import uvicorn

if __name__ == "__main__":
    # Local only by default. Set CHAIRGUIDE_HOST=0.0.0.0 to accept connections from other machines.
    host = os.getenv("CHAIRGUIDE_HOST", "127.0.0.1")
    port = int(os.getenv("CHAIRGUIDE_PORT", "8000"))
    print("=" * 70)
    print("  ChairGuide — AI Wheelchair Assistant")
    print(f"  Unified Web App and API Server: http://localhost:{port}")
    print(f"  Interactive OpenAPI Docs     : http://localhost:{port}/docs")
    print("=" * 70)
    uvicorn.run("backend.main:app", host=host, port=port, reload=False)
