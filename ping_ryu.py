import time
import subprocess
import json
import os
from datetime import datetime

URL = "http://127.0.0.1:8080/v1.0/topology/"
FLOW_URL = "http://127.0.0.1:8080/stats/flow/"
PORT_URL = "http://127.0.0.1:8080/stats/port/"
PORTDESC_URL = "http://127.0.0.1:8080/stats/portdesc/"
endpoints = ["switches", "links", "hosts"]
state_json = "topology.json"
last_counters = {} 

if os.path.exists(state_json):
    with open(state_json) as f:
        state = json.load(f)
else:
    state = {}

state.setdefault("timestamp", None)
state.setdefault("switches", {})
state.setdefault("links", [])
state.setdefault("hosts", {})
state.setdefault("flows", {})
state.setdefault("traffic", {})


def get_switches(data):
    switches = {}
    for switch in data:
        switches[switch["dpid"]] = {
            "ports": [
                {
                    "port_no": port["port_no"],
                    "name": port["name"],
                    "hw_addr": port["hw_addr"],
                }
                for port in switch["ports"]
            ]
        }
    state["switches"] = switches

def port_info(port):
    return {
        "dpid": port["dpid"],
        "port_no": port["port_no"],
        "hw_addr": port["hw_addr"],
        "name": port["name"],
    }


def get_links(data):
    links = []
    seen = []

    for link in data:
        src = link["src"]
        dst = link["dst"]

        this_way = (src["dpid"], src["port_no"], dst["dpid"], dst["port_no"])
        other_way = (dst["dpid"], dst["port_no"], src["dpid"], src["port_no"])

        if other_way in seen:
            continue
        seen.append(this_way)

        links.append({
            "src": port_info(src),
            "dst": port_info(dst),
        })

    state["links"] = links

def get_down_ports():
    down = set()
    for dpid in state["switches"]:
        dpid_int = int(dpid, 16)
        result = subprocess.run(
            ["curl", "-s", f"{PORTDESC_URL}{dpid_int}"], capture_output=True, text=True)
        for port in json.loads(result.stdout)[str(dpid_int)]:
            if port["port_no"] == "LOCAL":
                continue
            # bit 0 is PORT_DOWN in config and LINK_DOWN in state
            if (port["config"] | port["state"]) & 1:
                down.add((dpid, f"{port['port_no']:08x}"))
    return down


def get_hosts(data):
    down_ports = get_down_ports()
    hosts = {}
    for host in data:
        if not host["ipv4"]:  # IP not known yet, or not a real host
            continue
        port = port_info(host["port"])
        hosts[host["mac"]] = {
            "ipv4": host["ipv4"],
            "ipv6": host["ipv6"],
            "port": port,
            "link_up": (port["dpid"], port["port_no"]) not in down_ports,
        }

    state["hosts"] = hosts


def get_flows():
    flows = {}
    for dpid in state["switches"]:
        dpid_int = int(dpid, 16)
        result = subprocess.run(
            ["curl", "-s", f"{FLOW_URL}{dpid_int}"], capture_output=True, text=True)
        data = json.loads(result.stdout)
        flows[dpid] = [
            {
                "table_id": flow["table_id"],
                "priority": flow["priority"],
                "match": flow["match"],
                "actions": flow["actions"],
                "idle_timeout": flow["idle_timeout"],
                "hard_timeout": flow["hard_timeout"],
            }
            for flow in data[str(dpid_int)]
        ]
    state["flows"] = flows

def get_traffic():
    traffic = {}
    now = time.time()
    for dpid in state["switches"]:
        dpid_int = int(dpid, 16)
        result = subprocess.run(
            ["curl", "-s", f"{PORT_URL}{dpid_int}"], capture_output=True, text=True)
        data = json.loads(result.stdout)
        traffic[dpid] = {}
        for port in data[str(dpid_int)]:
            if port["port_no"] == "LOCAL":
                continue
            port_no = f"{port['port_no']:08x}" 
            counters = [port["rx_bytes"], port["tx_bytes"],
                        port["rx_packets"], port["tx_packets"]]
            rates = [0, 0, 0, 0]
            if (dpid, port_no) in last_counters:
                old_time, old_counters = last_counters[(dpid, port_no)]
                seconds = now - old_time
                rates = [max(0, new - old) / seconds
                         for new, old in zip(counters, old_counters)]
            last_counters[(dpid, port_no)] = (now, counters)
            traffic[dpid][port_no] = {
                "rx_bytes_per_s": round(rates[0]),
                "tx_bytes_per_s": round(rates[1]),
                "rx_packets_per_s": round(rates[2]),
                "tx_packets_per_s": round(rates[3]),
            }
    state["traffic"] = traffic


def save_state():
    state["timestamp"] = datetime.now().isoformat(timespec="seconds")
    with open(state_json, "w") as f:
        json.dump(state, f, indent=4)


def get_info(endpoint):
    url = f"{URL}{endpoint}"
    result = subprocess.run(
        ["curl", "-s", url], capture_output=True, text=True)
    data = json.loads(result.stdout)
    if endpoint == "switches":
        get_switches(data)
    if endpoint == "links":
        get_links(data)
    if endpoint == "hosts":
        get_hosts(data)


def fetch_state() -> dict: 
    for endpoint in endpoints:
        try:
            get_info(endpoint)
        except Exception as e:
            print("Pinged Ryu controller: FAILED", e)
    try:
        get_flows()
    except Exception as e:
        print("Fetching flows: FAILED", e)
    try:
        get_traffic()
    except Exception as e:
        print("Fetching traffic: FAILED", e)
    save_state()
    return state.copy()


if __name__ == "__main__":
    while True:
        fetch_state()
        time.sleep(60)

## to run python3 ping_ryu.py
