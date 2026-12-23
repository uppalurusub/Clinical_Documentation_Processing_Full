"""Start the API for the pilot: preflight first, then one uvicorn process (no reload).

    python -m backend.deploy.serve                 # uses .env (see python -m backend.deploy.configure)
    python -m backend.deploy.serve --skip-checks   # start without the preflight

Opens:  http://<host>:<port>/demo   demonstration page
        http://<host>:<port>/docs   interactive API documentation
Stop with Ctrl+C. Only one server may use a storage folder (the storage lock enforces it).
"""
from __future__ import annotations

import argparse
import sys


def main() -> int:
    ap = argparse.ArgumentParser(description="Start the Clinical NLP API for the pilot")
    ap.add_argument("--skip-checks", action="store_true")
    a = ap.parse_args()

    from backend.core.settings import get_settings
    from backend.deploy.preflight import preflight
    s = get_settings()
    if not a.skip_checks:
        r = preflight(save=True)
        for c in r["checks"]:
            if c["status"] != "PASS":
                print(f"[{c['status']}] {c['name']}: {c['detail']}")
        if not r["ready"]:
            print("Preflight failed - fix the FAIL items above (or use --skip-checks).", file=sys.stderr)
            return 1

    from backend.deploy.storage import StorageLock
    other = StorageLock(s).holder()
    if other:
        print(f"Storage is in use by pid {other.get('pid')} ({other.get('owner')}). Stop that server first.",
              file=sys.stderr)
        return 2

    shown = "localhost" if s.host in ("0.0.0.0", "127.0.0.1") else s.host
    print(f"\n{s.app_name} {s.app_version} ({s.environment})")
    print(f"  demo page : http://{shown}:{s.port}/demo")
    print(f"  API docs  : http://{shown}:{s.port}/docs")
    print(f"  storage   : {s.storage_dir or s.outputs_dir}\n")
    import uvicorn
    uvicorn.run("backend.api.main:app", host=s.host, port=s.port, reload=False, workers=1,
                log_level=s.log_level.lower())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
