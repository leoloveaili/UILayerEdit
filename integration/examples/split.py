"""Call a deployed integration API. Explicit --approve starts production."""
import argparse
import os
from pathlib import Path
from time import monotonic, sleep

import httpx


def wait(client, route, ready, deadline):
    seen = None
    while monotonic() < deadline:
        response = client.get(route)
        response.raise_for_status()
        state = response.json()
        event = state.get("lastEvent") or {}
        if event.get("id") != seen:
            print(state["status"], state["progress"], event.get("message", ""), flush=True)
            seen = event.get("id")
        if state["status"] in ready:
            return state
        if state["status"] in ("failed", "uncertain", "cancelled", "quota_paused", "unavailable", "partial"):
            raise RuntimeError(state.get("issue") or state.get("unknownCalls") or state["status"])
        sleep(2)
    raise TimeoutError("Timed out waiting for this run. Keep the run ID and query it again.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--key", required=True, help="Reuse this key for retries of the same upload.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8011")
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--exclude", action="append", default=[], help="Asset ID to omit. Repeat for multiple.")
    parser.add_argument("--output", type=Path, default=Path("game-ui.zip"))
    args = parser.parse_args()
    headers = {"Authorization": "Bearer " + os.environ["GAMEUI_INTEGRATION_TOKEN"]}
    with httpx.Client(base_url=args.base_url.rstrip("/") + "/integration/v1/", headers=headers, timeout=90) as client:
        with args.image.open("rb") as source:
            receipt = client.post("runs", headers={"Idempotency-Key": args.key}, data={"name": args.image.stem},
                                  files={"image": (args.image.name, source)})
        receipt.raise_for_status()
        run = "runs/" + receipt.json()["runId"]
        print("Run:", run, flush=True)
        deadline = monotonic() + 3600
        state = wait(client, run, {"awaiting_confirmation", "producing", "completed", "partial"}, deadline)
        if state["status"] == "awaiting_confirmation":
            print("Plan version:", state["planVersion"], "Warnings:", state["warnings"], flush=True)
            if not args.approve:
                return
            pending = {warning["assetId"] for warning in state["warnings"] if warning.get("assetId")
                       and (warning.get("excludeByDefault") or warning["code"] in ("unplaced_asset", "unclear_layer"))}
            remaining_ambiguities = [w for w in state["warnings"] if w.get("assetId") not in pending]
            if remaining_ambiguities:
                raise RuntimeError("Review the flagged layers in this plan before invoking approve_split.")
            confirmed = client.post(run + "/approve", json={"planVersion": state["planVersion"],
                                                         "excluded": sorted(pending | set(args.exclude))})
            confirmed.raise_for_status()
        if not args.approve:
            return
        state = wait(client, run, {"completed", "partial"}, deadline)
        with client.stream("GET", run + "/delivery", params={"revision": state["revision"], "format": "unity"}) as pack:
            pack.raise_for_status()
            with args.output.open("wb") as target:
                for chunk in pack.iter_bytes():
                    target.write(chunk)
            print(args.output, pack.headers.get("X-GameUI-Review-State"), flush=True)


if __name__ == "__main__":
    main()
