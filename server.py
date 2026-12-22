"""Start the web app:  python server.py   (add --demo to use sample data)"""
import argparse

import uvicorn

from tracker.api import DIST, create_app
from tracker.demo import demo_store
from tracker.store import Store

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Expense tracker web app")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--demo", action="store_true", help="use sample data")
    args = parser.parse_args()
    if not DIST.is_dir():
        print("The frontend is not built yet. In the frontend folder, run: npm install, then npm run build")
    print(f"Open http://localhost:{args.port}   (Ctrl+C to stop)", flush=True)
    uvicorn.run(create_app(demo_store() if args.demo else Store()), host="127.0.0.1",
                port=args.port, log_level="warning", timeout_graceful_shutdown=1)
