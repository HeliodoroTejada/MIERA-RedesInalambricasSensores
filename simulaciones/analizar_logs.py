#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script de analisis de logs MQTT de Cooja para la memoria (Seccion 4).

Uso:
    python3 analizar_logs.py --logs-dir ~/contiki-ng/simulaciones/logs --out-dir ./resultados

Que hace:
1. Recorre todos los archivos .log en --logs-dir con el formato:
   n<N>_s<SALTOS>_rx<RX>_sem<SEMILLA>.log
   Ejemplo: n5_s1_rx100_sem123458.log
2. Parsea cada linea generada por:
   docker exec mosquitto mosquitto_sub -t 'iot-2/#' -F '%I %t %p'
3. Calcula por cada ejecucion (semilla):
   - Tiempo de incorporacion: Delta_T = Uptime(Seq #1) - 30 (media, min, max)
   - Tasa de entrega (PDR %): mensajes recibidos / esperados (descartando los 2 primeros min opcionalmente)
   - Latencia RTT (ms) (excluyendo Seq #1 donde vale 0): media, p95, max
   - RSSI (dBm): medio, min, max
   - Numero de padres RPL distintos (Def Route)
4. Agrupa las semillas por configuracion (N, Saltos, RX) y calcula media y desviacion tipica.
5. Exporta:
   - resultados_por_semilla.csv
   - resumen_por_configuracion.csv
   - Graficas PNG listas para la memoria (si matplotlib esta instalado).
"""

import argparse
import csv
import json
import math
import os
import re
from collections import defaultdict
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

try:
    import matplotlib.pyplot as plt
except ImportError:
    plt = None


FILENAME_RE = re.compile(
    r"n(?P<nodes>\d+)_s(?P<hops>\d+)_rx(?P<rx>\d+)_sem(?P<seed>[^.]+)\.log$",
    re.IGNORECASE,
)


def mean_std(values):
    if not values:
        return 0.0, 0.0
    n = len(values)
    m = sum(values) / n
    if n < 2:
        return m, 0.0
    var = sum((x - m) ** 2 for x in values) / (n - 1)
    return m, math.sqrt(var)


def percentile(values, p):
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(s[int(k)])
    return float(s[f] * (c - k) + s[c] * (k - f))


def parse_log(filepath, warmup_sec=120):
    """Parsea un fichero .log de mosquitto_sub -F '%I %t %p'."""
    records_by_node = defaultdict(list)

    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            # Formato: ISO_TIMESTAMP TOPIC JSON_PAYLOAD
            idx = line.find("{")
            if idx == -1:
                continue
            payload_str = line[idx:]
            try:
                payload = json.loads(payload_str)
            except json.JSONDecodeError:
                continue

            d = payload.get("d", payload)
            node = d.get("Node")
            seq = d.get("Seq #")
            uptime = d.get("Uptime (sec)")
            rtt = d.get("RTT (ms)")
            rssi = d.get("RSSI (dBm)")
            def_route = d.get("Def Route", "")

            if node is None or seq is None or uptime is None:
                continue

            records_by_node[int(node)].append({
                "seq": int(seq),
                "uptime": int(uptime),
                "rtt": float(rtt) if rtt is not None else None,
                "rssi": float(rssi) if rssi is not None else None,
                "def_route": str(def_route),
            })

    if not records_by_node:
        return None

    # 1. Tiempo de incorporacion: Delta_T = Uptime(Seq #1) - 30
    join_times = []
    # 2. Tasa de entrega (PDR) en regimen estacionario (uptime >= warmup_sec) o global
    total_rx = 0
    total_expected = 0
    # 3. RTT (ms) excluyendo Seq #1 (y aplicando warmup opcional)
    rtts_all = []
    rtts_steady = []
    # 4. RSSI (dBm) y rutas
    rssis = []
    routes = set()

    for node, recs in records_by_node.items():
        recs.sort(key=lambda r: r["seq"])
        # Buscar Seq #1
        seq1 = next((r for r in recs if r["seq"] == 1), recs[0])
        join_times.append(max(0, seq1["uptime"] - 30))

        seqs = [r["seq"] for r in recs]
        min_seq, max_seq = min(seqs), max(seqs)
        # Paquetes unicos recibidos / rango esperado
        unique_seqs = set(seqs)
        total_rx += len(unique_seqs)
        total_expected += (max_seq - min_seq + 1)

        for r in recs:
            if r["rssi"] is not None:
                rssis.append(r["rssi"])
            if r["def_route"]:
                routes.add(r["def_route"])
            if r["rtt"] is not None and r["seq"] > 1:
                rtts_all.append(r["rtt"])
                if r["uptime"] >= warmup_sec:
                    rtts_steady.append(r["rtt"])

    pdr_pct = (100.0 * total_rx / total_expected) if total_expected > 0 else 0.0
    rtt_source = rtts_steady if rtts_steady else rtts_all
    rtt_mean, rtt_std = mean_std(rtt_source)
    rtt_p95 = percentile(rtt_source, 95)
    rtt_max = max(rtt_source) if rtt_source else 0.0

    join_mean, _ = mean_std(join_times)
    rssi_mean, rssi_std = mean_std(rssis)

    return {
        "n_nodes_detected": len(records_by_node),
        "msgs_rx": total_rx,
        "msgs_expected": total_expected,
        "pdr_pct": pdr_pct,
        "join_mean_s": join_mean,
        "join_min_s": min(join_times) if join_times else 0,
        "join_max_s": max(join_times) if join_times else 0,
        "rtt_mean_ms": rtt_mean,
        "rtt_std_ms": rtt_std,
        "rtt_p95_ms": rtt_p95,
        "rtt_max_ms": rtt_max,
        "rssi_mean_dbm": rssi_mean,
        "rssi_min_dbm": min(rssis) if rssis else 0.0,
        "rssi_max_dbm": max(rssis) if rssis else 0.0,
        "num_def_routes": len(routes),
    }


def save_csv(path, fieldnames, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_plots(summary_rows, out_dir):
    if plt is None:
        print("[AVISO] matplotlib no esta instalado; se omiten las graficas PNG.")
        return

    def plot_scenario(filtered, x_key, x_label, title, filename):
        if not filtered:
            return
        filtered.sort(key=lambda r: r[x_key])
        xs = [str(r[x_key]) for r in filtered]
        rtt_m = [r["rtt_mean_ms"] for r in filtered]
        rtt_s = [r["rtt_std_ms"] for r in filtered]
        rtt_p95 = [r["rtt_p95_ms"] for r in filtered]
        pdr_m = [r["pdr_mean_pct"] for r in filtered]
        pdr_s = [r["pdr_std_pct"] for r in filtered]
        join_m = [r["join_mean_s"] for r in filtered]
        join_s = [r["join_std_s"] for r in filtered]

        fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
        fig.suptitle(title, fontsize=13, fontweight="bold")

        # RTT
        axes[0].bar(xs, rtt_m, yerr=rtt_s, capsize=5, color="#4C72B0", alpha=0.85, label="Media ± std")
        axes[0].plot(xs, rtt_p95, marker="o", color="#C44E52", linewidth=2, label="P95")
        axes[0].set_title("Latencia RTT (ms)")
        axes[0].set_xlabel(x_label)
        axes[0].set_ylabel("ms")
        axes[0].grid(axis="y", linestyle="--", alpha=0.5)
        axes[0].legend()

        # PDR
        axes[1].bar(xs, pdr_m, yerr=pdr_s, capsize=5, color="#55A868", alpha=0.85)
        axes[1].set_title("Tasa de entrega (%)")
        axes[1].set_xlabel(x_label)
        axes[1].set_ylabel("%")
        axes[1].set_ylim(0, 108)
        axes[1].grid(axis="y", linestyle="--", alpha=0.5)

        # Tiempo de incorporacion
        axes[2].bar(xs, join_m, yerr=join_s, capsize=5, color="#DD8452", alpha=0.85)
        axes[2].set_title("Tiempo de incorporacion (s)")
        axes[2].set_xlabel(x_label)
        axes[2].set_ylabel("s")
        axes[2].grid(axis="y", linestyle="--", alpha=0.5)

        plt.tight_layout(rect=[0, 0, 1, 0.93])
        plt.savefig(out_dir / filename, dpi=150)
        plt.close(fig)

    # Escenario 1: Variar N (hops=1, rx=100)
    esc1 = [r for r in summary_rows if r["hops"] == 1 and r["rx"] == 100]
    plot_scenario(esc1, "nodes", "Numero de nodos (N)", "Escenario 1: Numero de nodos (1 salto, RX 100%)", "esc1_nodos.png")

    # Escenario 2: Variar Saltos (nodes=5, rx=100)
    esc2 = [r for r in summary_rows if r["nodes"] == 5 and r["rx"] == 100]
    plot_scenario(esc2, "hops", "Numero de saltos", "Escenario 2: Numero de saltos (N=5, RX 100%)", "esc2_saltos.png")

    # Escenario 3: Variar RX (nodes=5, hops=1)
    esc3 = [r for r in summary_rows if r["nodes"] == 5 and r["hops"] == 1]
    plot_scenario(esc3, "rx", "Success ratio RX (%)", "Escenario 3: Calidad del enlace (N=5, 1 salto)", "esc3_calidad_enlace.png")


def main():
    parser = argparse.ArgumentParser(description="Analizador de logs MQTT de Cooja")
    parser.add_argument(
        "--logs-dir",
        default=os.path.expanduser("~/contiki-ng/simulaciones/logs"),
        help="Directorio con los archivos .log",
    )
    parser.add_argument(
        "--out-dir",
        default=os.path.expanduser("~/contiki-ng/simulaciones/resultados"),
        help="Directorio donde guardar CSVs y graficas",
    )
    parser.add_argument(
        "--warmup-sec",
        type=int,
        default=120,
        help="Segundos iniciales a descartar para el calculo de RTT en regimen estacionario (por defecto 120s)",
    )
    args = parser.parse_args()

    logs_dir = Path(args.logs_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    log_files = sorted(logs_dir.glob("*.log"))
    if not log_files:
        print(f"[ERROR] No se encontraron archivos .log en {logs_dir}")
        return

    per_seed_rows = []
    grouped = defaultdict(list)

    for lf in log_files:
        m = FILENAME_RE.match(lf.name)
        if m:
            nodes = int(m.group("nodes"))
            hops = int(m.group("hops"))
            rx = int(m.group("rx"))
            seed = m.group("seed")
        else:
            # Si no cumple el patron, se mete igualmente para no perder el analisis
            nodes, hops, rx, seed = -1, -1, -1, lf.stem

        metrics = parse_log(lf, warmup_sec=args.warmup_sec)
        if metrics is None:
            print(f"[AVISO] Log vacio o sin JSON valido: {lf.name}")
            continue

        row = {
            "file": lf.name,
            "nodes": nodes if nodes != -1 else metrics["n_nodes_detected"],
            "hops": hops,
            "rx": rx,
            "seed": seed,
            **metrics,
        }
        per_seed_rows.append(row)
        grouped[(row["nodes"], row["hops"], row["rx"])].append(row)

    # Guardar CSV por semilla
    if per_seed_rows:
        per_seed_fields = list(per_seed_rows[0].keys())
        save_csv(out_dir / "resultados_por_semilla.csv", per_seed_fields, per_seed_rows)

    # Resumen por configuracion (media y std entre semillas)
    summary_rows = []
    for (nodes, hops, rx), items in sorted(grouped.items()):
        pdr_m, pdr_s = mean_std([i["pdr_pct"] for i in items])
        join_m, join_s = mean_std([i["join_mean_s"] for i in items])
        rtt_m, rtt_s = mean_std([i["rtt_mean_ms"] for i in items])
        rtt_p95_m, rtt_p95_s = mean_std([i["rtt_p95_ms"] for i in items])
        rtt_max_m, rtt_max_s = mean_std([i["rtt_max_ms"] for i in items])
        rssi_m, rssi_s = mean_std([i["rssi_mean_dbm"] for i in items])

        summary_rows.append({
            "nodes": nodes,
            "hops": hops,
            "rx": rx,
            "num_seeds": len(items),
            "pdr_mean_pct": round(pdr_m, 2),
            "pdr_std_pct": round(pdr_s, 2),
            "join_mean_s": round(join_m, 2),
            "join_std_s": round(join_s, 2),
            "rtt_mean_ms": round(rtt_m, 2),
            "rtt_std_ms": round(rtt_s, 2),
            "rtt_p95_ms": round(rtt_p95_m, 2),
            "rtt_p95_std_ms": round(rtt_p95_s, 2),
            "rtt_max_ms": round(rtt_max_m, 2),
            "rtt_max_std_ms": round(rtt_max_s, 2),
            "rssi_mean_dbm": round(rssi_m, 2),
            "rssi_std_dbm": round(rssi_s, 2),
        })

    if summary_rows:
        save_csv(out_dir / "resumen_por_configuracion.csv", list(summary_rows[0].keys()), summary_rows)
        generate_plots(summary_rows, out_dir)

    print(f"\nProcesados {len(per_seed_rows)} logs en {len(summary_rows)} configuraciones.")
    print(f"Resultados guardados en: {out_dir}\n")
    print(f"{'N':>3} {'Hops':>4} {'RX':>4} {'Sem':>3} | {'PDR (%)':>12} | {'Join (s)':>12} | {'RTT media (ms)':>16} | {'RTT p95':>8} | {'RTT max':>8} | {'RSSI':>7}")
    print("-" * 102)
    for r in summary_rows:
        print(
            f"{r['nodes']:>3} {r['hops']:>4} {r['rx']:>4} {r['num_seeds']:>3} | "
            f"{r['pdr_mean_pct']:>6.2f}±{r['pdr_std_pct']:<5.2f} | "
            f"{r['join_mean_s']:>6.2f}±{r['join_std_s']:<5.2f} | "
            f"{r['rtt_mean_ms']:>8.1f}±{r['rtt_std_ms']:<7.1f} | "
            f"{r['rtt_p95_ms']:>8.1f} | "
            f"{r['rtt_max_ms']:>8.1f} | "
            f"{r['rssi_mean_dbm']:>7.1f}"
        )


if __name__ == "__main__":
    main()
