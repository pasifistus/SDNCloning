from mininet.net import Mininet
from mininet.node import OVSSwitch, RemoteController
from mininet.link import TCLink
from mininet.cli import CLI
import subprocess
import json
import re
from pathlib import Path
from typing import Tuple
import time
#from deepdiff import DeepDiff

URL = "http://127.0.0.1:8080/v1.0/topology/switches" 

class ModularMininet(Mininet):
    #pass args to super and define helpers variables.
    def __init__(self, *args, **kwargs):
        self._running = False
        super().__init__(*args, **kwargs)
        self.switch_obj_dpid = {}
        self.mac_to_host = {}
        self.flows = {}
        self.ryu_process = None

    #start
    def start(self):
        super().start()
        self._running = True
        self.sync_flows(self.flows)

    #stop with force stop in case of error shutting down
    def stop(self):
        self._running = False
        try:
            super().stop()
        finally:
            if self.ryu_process is not None:
                if self.ryu_process.poll() is None:
                    self.ryu_process.terminate()
                try:
                    self.ryu_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.ryu_process.kill()
                    self.ryu_process.wait()
                self.ryu_process = None

    def addLink(self, node1, node2, port1=None, port2=None, cls=None, **params):
        #look up node from self if passed as str value
        node1 = self[node1] if isinstance(node1, str) else node1
        node2 = self[node2] if isinstance(node2, str) else node2
        #check the interfaces are free
        for node, port in ((node1, port1), (node2, port2)):
            if port is not None and port in node.intfs:
                raise ValueError(f"Port {port} on {node.name} is already in use")
        #check the node/interface dosent connect to itself
        if node1 is node2 and port1 is not None and port1 == port2:
            raise ValueError("A link must connect two different ports")

        link = super().addLink(node1, node2, port1=port1, port2=port2,
                               cls=cls, **params)
        
        #attach interfaces to the switches when net is running
        if self._running:
            for interface in (link.intf1, link.intf2):
                switch = interface.node
                if switch in self.switches:
                    switch.attach(interface)
                    if isinstance(switch, OVSSwitch):
                        switch.vsctl("set", "Interface", interface.name,
                                     f"ofport_request={switch.ports[interface]}")
        return link
    
    #format flow dict into arguments from applying flow trough cli
    @staticmethod
    def flow_to_rule(flow) -> str:
        parts = [
            f"table={flow['table_id']}",
            f"priority={flow['priority']}",
            f"idle_timeout={flow['idle_timeout']}",
            f"hard_timeout={flow['hard_timeout']}",
        ]
        for key, value in flow["match"].items():
            parts.append(f"{key}={value}")

        actions = ",".join(flow["actions"]).lower() or "drop"
        parts.append(f"actions={actions}") 
        return ",".join(parts)

    #detech link from a running net and delete it
    def delLink(self, link):
        if link not in self.links:
            return
        if self._running:
            for interface in (link.intf1, link.intf2):
                if interface.node in self.switches:
                    interface.node.detach(interface)
        super().delLink(link)

    #delete links connected to a node
    def _delete_node_links(self, node):
        for link in list(self.links):
            if node in (link.intf1.node, link.intf2.node):
                self.delLink(link)

    #delete switch, delete links to it first
    def deleteSwitch(self, dpid) -> bool:
        name = self.switch_obj_dpid.get(dpid)
        switch = self.nameToNode.get(name)
        if switch is None:
            self.switch_obj_dpid.pop(dpid, None)
            return False
        self._delete_node_links(switch)
        self.delSwitch(switch)
        self.switch_obj_dpid.pop(dpid, None)
        return True

    def deleteHost(self, mac) -> bool:
        name = self.mac_to_host.get(mac)
        host = self.nameToNode.get(name)
        if host is None:
            self.mac_to_host.pop(mac, None)
            return False
        self._delete_node_links(host)
        self.delHost(host)
        self.mac_to_host.pop(mac, None)
        return True

    def deleteLinkAtPort(self, switch_name: str, port: int) -> None:
        switch = self.nameToNode.get(switch_name)
        interface = switch.intfs.get(port) if switch is not None else None
        if interface is not None and interface.link is not None:
            self.delLink(interface.link)

    #return witch by dpid
    def _switch_for_dpid(self, dpid):
        switch = self.nameToNode.get(self.switch_obj_dpid.get(dpid))
        if switch is None:
            raise ValueError(f"Unknown switch DPID: {dpid}")
        return switch

    def _add_topology_switch(self, dpid):
        name = f"ts{int(dpid, 16)}"
        if name in self.nameToNode:
            raise ValueError(f"Switch {name} already exists")
        switch = self.addSwitch(name, dpid=dpid)
        self.switch_obj_dpid[dpid] = name
        if self._running:
            switch.start(self.controllers)
        return switch

    def _add_topology_link(self, metadata):
        src, dst = metadata["src"], metadata["dst"]
        return self.addLink(
            self._switch_for_dpid(src["dpid"]),
            self._switch_for_dpid(dst["dpid"]),
            port1=int(src["port_no"], 16),
            port2=int(dst["port_no"], 16),
            intfName1=f"t{src['name']}",
            intfName2=f"t{dst['name']}",
            addr1=src["hw_addr"],
            addr2=dst["hw_addr"]
        )

    def _remove_topology_link(self, metadata):
        #exstract enpoints of links
        src, dst = metadata["src"], metadata["dst"]
        node1 = self.nameToNode.get(self.switch_obj_dpid.get(src["dpid"]))
        node2 = self.nameToNode.get(self.switch_obj_dpid.get(dst["dpid"]))
        
        #abort if switches dont exist
        if node1 is None or node2 is None:
            return
        #check port exist at each switch
        interface = node1.intfs.get(int(src["port_no"], 16))
        if interface is None or interface.link is None:
            return
        link = interface.link
        peer = link.intf2 if link.intf1 is interface else link.intf1
        if peer.node is node2 and node2.ports.get(peer) == int(dst["port_no"], 16):
            self.delLink(link)

    def _add_topology_host(self, mac, metadata):
        switch = self._switch_for_dpid(metadata["port"]["dpid"])
        port = int(metadata["port"]["port_no"], 16)
        if port in switch.intfs:
            raise ValueError(f"Port {port} on {switch.name} is already in use")
        
        #derive unique name from the ipv4 adress
        ipv4 = metadata["ipv4"]
        name = f"th{ipv4[0].split('.')[3]}" if ipv4 else None
        
        #fallback that iterates from number of hosts untill a name is free
        index = len(self.hosts) + 1
        while name is None or name in self.nameToNode:
            name = f"th{index}"
            index += 1
        
        #add host and its corresponding link
        host = self.addHost(name, ip=ipv4[0] if ipv4 else None, mac=mac)
        self.mac_to_host[mac] = name
        self.addLink(host, switch, port1=0, port2=port,
                     intfName2=f"t{metadata['port']['name']}", addr1=mac,
                     addr2=metadata["port"]["hw_addr"])
        # if the netowrk is running apply the configuration just made
        if self._running:
            host.configDefault()
        return host

    def sync_flows(self, flows: dict):
        #itereate ower existing switches and apply defined flow
        for switch in self.switches:
            switch_flow = flows.get(switch.dpid, [])
            # if name is None:
            #     continue
            rules = "".join(self.flow_to_rule(flow) + "\n" for flow in switch_flow)
            
            #flow is set trough the cli
            subprocess.run(
                ["ovs-ofctl", "-O", "OpenFlow13", "replace-flows", switch.name, "-"],
                input=rules, text=True, check=True
            )

    def sync_host_links(self, hosts: dict):
        for metadata in hosts.values():
            port = metadata["port"]
            switch = self.nameToNode.get(self.switch_obj_dpid.get(port["dpid"]))
            interface = switch.intfs.get(int(port["port_no"], 16)) if switch else None
            if interface is not None:
                interface.ifconfig("up" if metadata["link_up"] else "down")

                
    ##disect deepDiff dict and performed changed from it
    def modify(self, changes: dict) -> bool:
        #add hosts and switches that has been removed or added into dict's before applying the action laater
        additions = {"switches": {}, "hosts": {}}
        removals = {"switches": {}, "hosts": {}}
        for change, items in (("dictionary_item_added", additions),
                              ("dictionary_item_removed", removals)):
            for path, metadata in changes.get(change, {}).items():
                match = re.fullmatch(r"root\['(switches|hosts)'\]\['([^']+)'\]", path)
                if match:
                    section, key = match.groups()
                    items[section][key] = metadata
        #removig links defined in changes, than hosts and switches.
        for path, metadata in changes.get("iterable_item_removed", {}).items():
            if re.fullmatch(r"root\['links'\]\[\d+\]", path):
                self._remove_topology_link(metadata)
        for mac in removals["hosts"]:
            self.deleteHost(mac)
        for dpid in removals["switches"]:
            self.deleteSwitch(dpid)

        #adding switches than links before addings hosts
        for dpid in additions["switches"]:
            self._add_topology_switch(dpid)
        for path, metadata in changes.get("iterable_item_added", {}).items():
            if re.fullmatch(r"root\['links'\]\[\d+\]", path):
                self._add_topology_link(metadata)
        for mac, metadata in additions["hosts"].items():
            self._add_topology_host(mac, metadata)
        return True

#starts controller, bulds net object and returns it
def build(struct: dict) -> ModularMininet:
    net = ModularMininet(controller=RemoteController)
    try:
        #start a controller and wait 10 seconds before proceeding
        net.ryu_process = subprocess.Popen(
            ['ryu-manager', '--observe-links', '--ofp-tcp-listen-port', '6654', '--wsapi-port', '8081',
             "ryu.app.rest_topology", "ryu.app.simple_switch_13", "ryu.app.ofctl_rest"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(10)
        net.addController('c1', ip="127.0.0.1", port=6654)
        for dpid in struct["switches"]:
            net._add_topology_switch(dpid)
        for link in struct["links"]:
            net._add_topology_link(link)
        for mac, metadata in struct["hosts"].items():
            net._add_topology_host(mac, metadata)
        net.flows = struct.get("flows", {})
    except BaseException:
        net.stop()
        raise
    return net


def main():
    topology_path = Path(__file__).with_name("topology.json")
    with topology_path.open() as file:
        struct = json.load(file)

    net = build(struct)
    try:
        net.start()
        CLI(net)
    finally:
        net.stop()


if __name__ == "__main__":
    main()
