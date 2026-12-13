# Demo

PT = Physical Twin prompt, DT = Digital Twin prompt.

## Start

Four terminals, each in the VM (`vagrant ssh comnetsemu`, `cd ~/comnetsemu/SDNCloning`):

```bash
# 1: Ryu
sudo mn -c
ryu-manager --observe-links ryu.app.rest_topology ryu.app.simple_switch_13 ryu.app.ofctl_rest

# 2: PT
sudo python3 physical_twin.py

# 3: DT
sudo python3 copymachine.py

# 4: GUI, http://localhost:8082
python3 gui.py
```

## 1. Same network

Compare the two networks, then ping inside the twin to show that it works.

```
PT: net
DT: net
DT: th1 ping -c 3 10.0.0.3
```

After each change below, wait for `[twin] ... changed` in DT.

## 2. Link down and up

Take down the link between s1 and s2 in PT, and check that the twin loses it too. Then bring it back.

```
PT: link s1 s2 down
DT: net                          # ts1-ts2 is gone
DT: th1 ping -c 2 10.0.0.3       # fails

PT: link s1 s2 up                # wait 15 s before pinging
DT: th1 ping -c 2 10.0.0.3       # works
```

## 3. Flow rule (block h3)

Add a rule on s3 in PT that drops everything coming from h3 (port 2). Check that the rule is copied to ts3
and that 10.0.0.3 stops answering in the twin. Then delete the rule and check that it answers again.

```
PT: sh ovs-ofctl -O OpenFlow13 add-flow s3 "priority=100,in_port=2,actions=drop"
DT: sh ovs-ofctl -O OpenFlow13 dump-flows ts3     # rule is copied
DT: th1 ping -c 2 10.0.0.3                        # fails

PT: sh ovs-ofctl -O OpenFlow13 --strict del-flows s3 "priority=100,in_port=2"
DT: th1 ping -c 2 10.0.0.3                        # works
```

## 4. New host

Add h7 to s2 in PT, and check that the twin gets th7. The ping is needed so Ryu finds h7.

Paste into PT, all at once:

```
py net.addHost('h7', ip='10.0.0.7/24')
py net.addLink(h7, s2)
py s2.attach('s2-eth4')
py h7.configDefault()
h7 ping -c 3 h1
```

```
DT: net                          # th7 on ts2
DT: th7 ping -c 3 10.0.0.1       # works
```

## 5. New switch

Add s5 to s1 in PT, and check that the twin gets ts5. Then stop s5 and check that ts5 disappears.

Paste into PT:

```
py net.addSwitch('s5', protocols='OpenFlow13')
py net.addLink(s1, s5)
py s1.attach('s1-eth4')
py s5.start(net.controllers)
```

```
DT: net                          # ts5 on ts1
PT: switch s5 stop
DT: net                          # ts5 is gone

PT: py net.delLinkBetween(s1, s5)   # s5 is only off, this deletes it in PT too
PT: py net.delSwitch(s5)
```

## Stop

`exit` in DT, then PT. Ctrl+C in the others. Then `sudo mn -c`.

