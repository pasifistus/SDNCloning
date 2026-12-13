import json
import time
import urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

TWINS = {"physical": "http://127.0.0.1:8080", "digital": "http://127.0.0.1:8081"}
PAGE = Path(__file__).with_name("gui.html").read_bytes()
last_counters = {}


def get(url):
    with urllib.request.urlopen(url, timeout=3) as response:
        return json.load(response)


def port_rates(name, base, dpid):
    now = time.time()
    rates = {}
    for port in get(f"{base}/stats/port/{int(dpid, 16)}")[str(int(dpid, 16))]:
        if port["port_no"] == "LOCAL":
            continue
        port_no = f"{port['port_no']:08x}"
        total = port["rx_bytes"] + port["tx_bytes"]
        old = last_counters.get((name, dpid, port_no))
        rates[port_no] = max(0, total - old[1]) / (now - old[0]) if old else 0
        last_counters[(name, dpid, port_no)] = (now, total)
    return rates


def down_ports(base, dpid):
    ports = get(f"{base}/stats/portdesc/{int(dpid, 16)}")[str(int(dpid, 16))]
    return [f"{dpid}:{p['port_no']:08x}" for p in ports
            if p["port_no"] != "LOCAL" and (p["config"] | p["state"]) & 1]


def fetch_twin(name, base):
    try:
        switches = get(f"{base}/v1.0/topology/switches")
        state = {
            "switches": [s["dpid"] for s in switches],
            "links": get(f"{base}/v1.0/topology/links"),
            "hosts": get(f"{base}/v1.0/topology/hosts"),
            "traffic": {},
        }
        state["down"] = [p for dpid in state["switches"] for p in down_ports(base, dpid)]
        for dpid in state["switches"]:
            state["traffic"][dpid] = port_rates(name, base, dpid)
        return state
    except Exception as e:
        return {"error": str(e)}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/state":
            body = json.dumps({n: fetch_twin(n, b) for n, b in TWINS.items()}).encode()
            content_type = "application/json"
        else:
            body, content_type = PAGE, "text/html"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("GUI on http://localhost:8082")
    ThreadingHTTPServer(("0.0.0.0", 8082), Handler).serve_forever()

## to run: python3 gui.py  (after physical_twin.py and copymachine.py are running)
