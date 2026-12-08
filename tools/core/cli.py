"""
RiverGuard Tools CLI
"""

import argparse
from db_clearer.db_clear import run_clear
from db_seeder.preview import build_preview_html
from db_seeder.scenario_builder import load_scenario
from db_seeder.seed_db import seed_database
from simulator.simulator import run_simulator


def print_matrix():
    sc = load_scenario()
    gw = sc.get("gateway", "NODE-X")
    print(f"\n=== Cluster: {sc['cluster_name']} | LoRa->MQTT Gateway: {gw} ===")
    print(f"Center: {sc['center']['lat']}, {sc['center']['lng']} | Nodes: {len(sc['nodes'])}\n")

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

    p_seed = sub.add_parser("seed-db")
    p_seed.add_argument("--days", type=int, default=7)
    p_seed.add_argument("--interval-min", type=int, default=5)

    p_clear = sub.add_parser("clear-db")
    p_clear.add_argument("--mode", choices=["seeded", "all"], default="seeded")

    p_sim = sub.add_parser("simulate")
    p_sim.add_argument("--rate", type=float, default=3.0)

    sub.add_parser("matrix")
    sub.add_parser("preview")

    args = parser.parse_args()

    if args.cmd == "seed-db":
        seed_database(days=args.days, interval_min=args.interval_min)
    elif args.cmd == "clear-db":
        run_clear(mode=args.mode)
    elif args.cmd == "simulate":
        run_simulator(interval_sec=args.rate)
    elif args.cmd == "matrix":
        print_matrix()
    elif args.cmd == "preview":
        sc = load_scenario()
        path = build_preview_html(sc)
        print(f"[preview] Generated {path}")


if __name__ == "__main__":
    main()