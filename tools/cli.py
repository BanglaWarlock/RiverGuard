"""
RiverGuard Unified Tools CLI
Usage:
  python cli.py seed-db [--days 7] [--interval-min 5]
  python cli.py clear-db [--mode seeded|all]
  python cli.py simulate [--rate 3.0]
  python cli.py matrix
"""

import argparse
from db_clear import run_clear
from scenario_builder import load_scenario
from seed_db import seed_database
from simulator import run_simulator


def print_matrix():
    sc = load_scenario()
    gw = sc.get("gateway")
    print(f"\n=== Cluster: {sc['cluster_name']} | LoRa->MQTT Gateway: {gw} ===")
    print(f"Center: {sc['center']['lat']}, {sc['center']['lng']} | Total Nodes: {len(sc['nodes'])}\n")

    print("--- Pairwise Link Quality Matrix ---")
    print(f"{'Node A':<10} {'Node B':<10} {'A->B RSSI':>10} {'A->B Cost':>10} {'B->A RSSI':>10} {'B->A Cost':>10}")
    for l in sc["links"]:
        print(
            f"{l['a']:<10} {l['b']:<10} "
            f"{l['ab']['rssi']:>9.1f}dB {l['ab']['cost']:>10.1f} "
            f"{l['ba']['rssi']:>9.1f}dB {l['ba']['cost']:>10.1f}"
        )

    decisions = sc.get("routing_decisions", {})
    print(f"\n--- Sensor Uplink Paths to Gateway ({gw} -> MQTT) ---")
    for u in decisions.get("gateway_uplinks", []):
        print(f"  {u['node']:<8} -> {gw}: {u['reason']}")

    print("\n--- Multi-Hop Detours Over Weak Direct Links ---")
    for d in decisions.get("detours", []):
        print(f"  {d['source']} -> {d['destination']}: {d['reason']}")
    print()


def main():
    parser = argparse.ArgumentParser(prog="riverguard-tools")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_seed = sub.add_parser("seed-db", help="Clear old seeded data and seed fresh 7-day history")
    p_seed.add_argument("--days", type=int, default=7, help="Days of history to generate (default: 7)")
    p_seed.add_argument("--interval-min", type=int, default=5, help="Minutes between route reports (default: 5)")

    p_clear = sub.add_parser("clear-db", help="Clear seeded data only or wipe entire DB")
    p_clear.add_argument("--mode", choices=["seeded", "all"], default="seeded",
                         help="'seeded' removes sample nodes only; 'all' drops the whole DB")

    p_sim = sub.add_parser("simulate", help="Stream live MQTT messages continuing from seeder state")
    p_sim.add_argument("--rate", type=float, default=3.0, help="Seconds per full cluster cycle (default: 3.0)")

    sub.add_parser("matrix", help="Print the scenario link matrix and Dijkstra routing explanations")

    args = parser.parse_args()

    if args.cmd == "seed-db":
        seed_database(days=args.days, interval_min=args.interval_min)
    elif args.cmd == "clear-db":
        run_clear(mode=args.mode)
    elif args.cmd == "simulate":
        run_simulator(interval_sec=args.rate)
    elif args.cmd == "matrix":
        print_matrix()


if __name__ == "__main__":
    main()