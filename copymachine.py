from net_struct import ModularMininet, build
from ping_ryu import fetch_state
from deepdiff import DeepDiff
from threading import Event, Thread
#from myfile import myfunction
from mininet.cli import CLI

def copy(mininet : ModularMininet, oldtopo : dict, stop : Event):
    while not stop.wait(5):
            newtopo = fetch_state()
            diff = DeepDiff(
                oldtopo, newtopo,
                verbose_level=2,
                report_repetition=True,
                cutoff_distance_for_pairs=0,
                ignore_order_func=lambda level: level.path() == "root['links']",
            )
            mininet.modify(diff)
            mininet.sync_host_links(newtopo["hosts"])
            mininet.sync_flows(newtopo["flows"]) 
            for name in ("switches", "hosts", "links", "flows"):   
                if oldtopo[name] != newtopo[name]:                 
                    print(f"[twin] {name} changed")                           
            oldtopo = newtopo

def main():
    oldtopo = fetch_state()
    mininet = build(oldtopo)
    stop = Event()
    # A thread (not a Process) so the CLI sees the changes
    worker = Thread(target=copy, args=(mininet, oldtopo, stop), daemon=True)    
    try:
        mininet.start()
        worker.start()
        CLI(mininet)
    finally:
        stop.set()
        if worker.is_alive():
            worker.join()
        mininet.stop()

if __name__ == "__main__":
    main()

    


        

