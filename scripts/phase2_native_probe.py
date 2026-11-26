"""Authenticated QA commands for the actual player; never fabricates playback acks."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]

class NativeSession:
    def __init__(self, session=None):
        pointer = Path(os.environ["LOCALAPPDATA"]) / "BestiaryStudio/character-call-session.json"
        self.session = Path(session or json.loads(pointer.read_text())["session_dir"])
        self.info = json.loads((self.session / "runtime.json").read_text())
        self.headers = {"Authorization": "Bearer " + (self.session / "token").read_text().strip(), "Content-Type": "application/json"}

    def request(self, path, body=None, method=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.info["base_url"] + path, data=data, headers=self.headers, method=method)
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)

    def command(self, action, **extra):
        state = self.request("/v1/state")
        body = dict(command=action, character_id=state["active_character_id"], session_id=state["session_id"],
                    turn_id=state["turn_id"], sequence=state["sequence"], **extra)
        if not body["character_id"]: body.pop("character_id")
        return self.request("/v1/command", body)["state"]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["inspect", "incoming", "answer", "reject", "end", "camera", "prop", "submit", "interrupt"])
    p.add_argument("--character", default="P-003")
    p.add_argument("--call", default="phase2-native-call")
    p.add_argument("--value", default="ambient_listening")
    p.add_argument("--session")
    p.add_argument("--location", help="Registered scene ID, 'current', or 'random'")
    p.add_argument("--output", type=Path)
    p.add_argument("--overlay", action="store_true", help="Send the event through MOM INK's existing overlay transport")
    args = p.parse_args()
    native = NativeSession(args.session)
    if args.action in {"incoming", "answer", "reject", "end"}:
        body = dict(event="character_call." + args.action, character_id=args.character, call_id=args.call)
        if args.location and args.action == "incoming": body["location_id"] = args.location
        if args.overlay:
            req = urllib.request.Request("http://127.0.0.1:8778/api/character-call", data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Origin": "http://127.0.0.1:8778"})
            with urllib.request.urlopen(req, timeout=30) as r: result = json.load(r)
        else: result = native.request("/v1/character-call/event", body)
    elif args.action == "camera": result = native.command("set_camera_mode", value=args.value)
    elif args.action == "prop": result = native.command("next_prop")
    elif args.action == "submit": result = native.command("submit_text", text=args.value)
    elif args.action == "interrupt": result = native.command("interrupt")
    else:
        result = {"state": native.request("/v1/state"), "program": native.request("/v1/program"),
                  "calls": native.request("/v1/character-call/status"), "events": native.request("/v1/character-call/events")}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    state = result.get("state", result)
    print(json.dumps({k: state.get(k) for k in ("status", "call_state", "character_id", "call_id", "call_camera_mode", "name", "error")}))

if __name__ == "__main__": main()
