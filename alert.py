"""Send a phone notification (via ntfy.sh) for each confirmed pick not yet announced.

Needs the NTFY_TOPIC environment variable (a GitHub secret). Without it, does nothing.
Keeps alerted.json so the same pick is not sent twice.
"""
import json, os, sys, urllib.request

outdir = sys.argv[1] if len(sys.argv) > 1 else "."
topic = os.environ.get("NTFY_TOPIC", "").strip()
res = json.load(open(os.path.join(outdir, "results.json")))
state_path = os.path.join(outdir, "alerted.json")
sent = set(json.load(open(state_path))) if os.path.exists(state_path) else set()

if not topic:
    print("NTFY_TOPIC not set; no alerts sent")
    sys.exit(0)

new = []
for kind, items in (("Swing", res.get("swing", [])), ("Day", res.get("day", []))):
    for p in items:
        key = f"{kind}:{p['sym']}:{p['dir']}:{p['strike']}"
        if key not in sent:
            side = "call" if p["dir"] == 1 else "put"
            new.append((key, f"{kind} buy alert: {p['sym']} {side}",
                        f"Strike ${p['strike']}. Entry {p['entry']}, target {p['target']}, get out {p['exit']}. "
                        "Learning only. Not an order."))

for key, title, body in new:
    req = urllib.request.Request(f"https://ntfy.sh/{topic}", data=body.encode(),
                                 headers={"Title": title, "Priority": "high"}, method="POST")
    urllib.request.urlopen(req, timeout=20).read()
    sent.add(key)
    print("sent:", title)

json.dump(sorted(sent), open(state_path, "w"), indent=1)
print(f"{len(new)} new alert(s)")
