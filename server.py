"""Start the web app:  python server.py   (add --demo to use sample data)"""
import argparse
import os

import uvicorn

from tracker.api import DIST, create_app
from tracker.demo import demo_store
from tracker.public import VisitorStores
from tracker.store import Store

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Expense tracker web app")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    parser.add_argument("--demo", action="store_true", help="use sample data")
    parser.add_argument("--public", action="store_true",
                        help="host an online demo: sample data only, with a separate copy for each visitor")
    args = parser.parse_args()
    if not DIST.is_dir():
        print("The frontend is not built yet. In the frontend folder, run: npm install, then npm run build")
    print(f"Open http://localhost:{args.port}   (Ctrl+C to stop)", flush=True)
    if args.public:
        host = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
        app, address = create_app(VisitorStores(), [host] if host else []), "0.0.0.0"
    else:
        app, address = create_app(demo_store() if args.demo else Store()), "127.0.0.1"
    uvicorn.run(app, host=address,
                port=args.port, log_level="warning", timeout_graceful_shutdown=1)
