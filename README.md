# Digital Twin for SDN networks

## The task

Build a script that makes a **Digital Twin** of an SDN network.

- The real network is called the **Physical Twin**.
- The copy is called the **Digital Twin**.
- The script uses the **Ryu REST API** to read the topology (switches, links, hosts) and the traffic (flows, port stats).
- Everything is automatic.
- When the Physical Twin changes while running, the Digital Twin is updated to match.

## How to run

Run everything inside the ComNetsEmu VM. Each step needs its own terminal.

**1. Install the dependency**

```bash
pip3 install wheels/ordered_set-4.1.0-py3-none-any.whl wheels/deepdiff-7.0.1-py3-none-any.whl
```

**2. Start the Ryu controller for the Physical Twin**

```bash
ryu-manager --observe-links ryu.app.rest_topology ryu.app.simple_switch_13 ryu.app.ofctl_rest
```

**3. Start the Physical Twin**

```bash
sudo python3 physical_twin.py
```

**4. Start the Digital Twin**

```bash
sudo python3 copymachine.py
```

The Digital Twin starts its own Ryu controller (REST API on port `8081`).
Now try changing the Physical Twin, for example `link s1 s2 down` in its Mininet CLI.
Within about 10 seconds the Digital Twin will make the same change.

**5. (Optional) Open the GUI**

```bash
python3 gui.py
```

Then go to <http://localhost:8082> to see both twins side by side.

## The files

### `physical_twin.py`
Makes the Physical Twin: a small Mininet network with 4 switches and 6 hosts in a tree.
It connects to the Ryu controller and runs `pingAll` so Ryu can find the hosts.

### `ping_ryu.py`
Reads the network from Ryu.
The function `fetch_state()` asks the Ryu REST API (port `8080`) for switches, links, hosts, flows and traffic,
and returns them as one dictionary. It also saves it to `topology.json`.

### `net_struct.py`
Builds and changes the Digital Twin.
- `build()` makes a new Mininet network from the state that `ping_ryu.py` returns, and starts a second Ryu controller.
- `ModularMininet` is a Mininet that can add or remove switches, hosts and links while it is running.
- `modify()` applies the changes, and `sync_flows()` copies the flow rules.

### `copymachine.py`
The main script. It:
1. Reads the Physical Twin with `fetch_state()`.
2. Builds the Digital Twin with `build()`.
3. Every 10 seconds it reads the Physical Twin again, finds what changed (with `DeepDiff`), and updates the Digital Twin.
