#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Genera las figuras de la memoria a partir de los CSV de analizar_logs.py.

Uso:
    python3 generar_graficas.py --in-dir ./resultados --out-dir ./graficas

Salida (PNG, 300 dpi):
    fig1_escenario_nodos.png, fig2_escenario_saltos.png,
    fig3_escenario_enlace.png, fig4_rssi.png
"""

import argparse
import csv
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

AZUL, ROJO, VERDE, NARANJA, GRIS = "#3B6790", "#8B1E3F", "#4C8C5B", "#D98236", "#333333"

ESCENARIOS = [
    {
        "fichero": "fig1_escenario_nodos.png",
        "titulo": "Escenario 1: escalado por número de nodos (1 salto, RX = 100 %)",
        "corto": "Esc. 1: nodos",
        "clave": "nodes",
        "valores": [5, 10, 15],
        "fijos": {"hops": 1, "rx": 100},
        "etiqueta": lambda v: f"N = {v}",
        "eje_x": "Número de nodos",
    },
    {
        "fichero": "fig2_escenario_saltos.png",
        "titulo": "Escenario 2: escalado por número de saltos (N = 5, RX = 100 %)",
        "corto": "Esc. 2: saltos",
        "clave": "hops",
        "valores": [1, 2, 4],
        "fijos": {"nodes": 5, "rx": 100},
        "etiqueta": lambda v: f"{v} salto" if v == 1 else f"{v} saltos",
        "eje_x": "Número de saltos",
    },
    {
        "fichero": "fig3_escenario_enlace.png",
        "titulo": "Escenario 3: calidad del enlace (N = 5, 1 salto)",
        "corto": "Esc. 3: enlace",
        "clave": "rx",
        "valores": [100, 90, 70],
        "fijos": {"nodes": 5, "hops": 1},
        "etiqueta": lambda v: f"{v} %",
        "eje_x": "Success ratio RX",
    },
]


def leer_csv(ruta):
    if not ruta.is_file():
        sys.exit(f"[ERROR] No existe {ruta}")
    with open(ruta, newline="", encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    for fila in filas:
        for k, v in fila.items():
            if k not in ("file", "seed"):
                fila[k] = float(v)
    return filas


def clave_config(fila):
    return int(fila["nodes"]), int(fila["hops"]), int(fila["rx"])


def verificar_coherencia(resumen, semillas):
    """Comprueba que el resumen corresponde a los resultados por semilla."""
    metricas = [  # (columna por semilla, media en resumen, desviación en resumen)
        ("pdr_pct", "pdr_mean_pct", "pdr_std_pct"),
        ("join_mean_s", "join_mean_s", "join_std_s"),
        ("rtt_mean_ms", "rtt_mean_ms", "rtt_std_ms"),
        ("rtt_p95_ms", "rtt_p95_ms", None),
        ("rtt_max_ms", "rtt_max_ms", None),
        ("rssi_mean_dbm", "rssi_mean_dbm", "rssi_std_dbm"),
    ]
    for r in resumen:
        grupo = [s for s in semillas if clave_config(s) == clave_config(r)]
        if len(grupo) != int(r["num_seeds"]):
            sys.exit(f"[ERROR] {clave_config(r)}: el número de semillas no coincide")
        for col, col_media, col_std in metricas:
            xs = [s[col] for s in grupo]
            media = sum(xs) / len(xs)
            std = math.sqrt(sum((x - media) ** 2 for x in xs) / max(len(xs) - 1, 1))
            if abs(media - r[col_media]) > 0.011 or (col_std and abs(std - r[col_std]) > 0.011):
                sys.exit(f"[ERROR] {clave_config(r)}: {col_media} no coincide entre los CSV")


def seleccionar(resumen, esc):
    filas = []
    for v in esc["valores"]:
        cond = {**esc["fijos"], esc["clave"]: v}
        match = [r for r in resumen if all(int(r[k]) == x for k, x in cond.items())]
        if len(match) != 1:
            sys.exit(f"[ERROR] Falta o está duplicada la configuración {cond}")
        filas.append(match[0])
    return filas


def estilo(ax, titulo, xs, etiquetas, eje_x):
    ax.set_title(titulo, fontsize=10.5, pad=8)
    ax.set_xticks(xs)
    ax.set_xticklabels(etiquetas)
    ax.set_xlabel(eje_x)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.25)
    ax.set_axisbelow(True)


def barras(ax, xs, medias, stds, color, ancho):
    ax.bar(xs, medias, ancho, yerr=stds, capsize=4, color=color,
           error_kw={"ecolor": GRIS, "elinewidth": 1.2})


def anotar(ax, x, y, texto, color=GRIS):
    ax.annotate(texto, (x, y), xytext=(0, 5), textcoords="offset points",
                ha="center", va="bottom", fontsize=8, color=color)


def figura_escenario(resumen, esc, out_dir):
    filas = seleccionar(resumen, esc)
    etiquetas = [esc["etiqueta"](v) for v in esc["valores"]]
    xs = list(range(len(filas)))
    n_sem = sorted({int(r["num_seeds"]) for r in filas})
    n_txt = "/".join(map(str, n_sem))

    fig, (a_rtt, a_pdr, a_join) = plt.subplots(
        1, 3, figsize=(11, 5), gridspec_kw={"width_ratios": [1.35, 1, 1]})
    fig.suptitle(esc["titulo"], fontsize=12.5, fontweight="bold")

    # 1. RTT: barra y P95 centrados; la media va dentro de la barra para no pisar el P95
    medias = [r["rtt_mean_ms"] for r in filas]
    stds = [r["rtt_std_ms"] for r in filas]
    p95 = [r["rtt_p95_ms"] for r in filas]
    barras(a_rtt, xs, medias, stds, AZUL, 0.55)
    a_rtt.plot(xs, p95, color=ROJO, marker="D", linestyle="none", markersize=6)
    for x, m, s, p in zip(xs, medias, stds, p95):
        a_rtt.annotate(f"{m:.1f}\n±{s:.1f}", (x, m - s), xytext=(0, -4), textcoords="offset points",
                       ha="center", va="top", fontsize=8, color="white")
        anotar(a_rtt, x, p, f"{p:.1f}", ROJO)
    a_rtt.set_ylim(0, 1.3 * max(p95 + [m + s for m, s in zip(medias, stds)]))
    # El máximo va como texto bajo el eje para no comprimir la escala
    etiquetas_rtt = [f"{e}\nmáx. {r['rtt_max_ms']:.0f}" for e, r in zip(etiquetas, filas)]
    estilo(a_rtt, "Latencia RTT (ms)", xs, etiquetas_rtt, esc["eje_x"])
    a_rtt.set_ylabel("ms")

    # 2. PDR
    medias = [r["pdr_mean_pct"] for r in filas]
    stds = [r["pdr_std_pct"] for r in filas]
    barras(a_pdr, xs, medias, stds, VERDE, 0.55)
    for x, m, s in zip(xs, medias, stds):
        anotar(a_pdr, x, m + s, f"{m:.2f}%\n±{s:.2f}")
    a_pdr.set_ylim(0, 115)
    estilo(a_pdr, "Tasa de entrega, PDR (%)", xs, etiquetas, esc["eje_x"])
    a_pdr.set_ylabel("%")

    # 3. Tiempo de incorporación
    medias = [r["join_mean_s"] for r in filas]
    stds = [r["join_std_s"] for r in filas]
    barras(a_join, xs, medias, stds, NARANJA, 0.55)
    for x, m, s in zip(xs, medias, stds):
        anotar(a_join, x, m + s, f"{m:.1f} s\n(±{s:.1f})")
    a_join.set_ylim(0, 1.3 * max(m + s for m, s in zip(medias, stds)))
    estilo(a_join, "Tiempo de incorporación (s)", xs, etiquetas, esc["eje_x"])
    a_join.set_ylabel("s")

    leyenda = [
        plt.Rectangle((0, 0), 1, 1, color=AZUL, label="RTT medio"),
        plt.Line2D([], [], color=ROJO, marker="D", linestyle="none", label="P95: el 95 % de los envíos de una semilla ≤ valor (media entre semillas)"),
        plt.Line2D([], [], color=GRIS, marker="_", linestyle="none", markersize=10, label="± desv. típica"),
    ]
    fig.legend(handles=leyenda, loc="lower center", bbox_to_anchor=(0.5, 0.075),
               ncol=3, frameon=False, fontsize=8.5)
    fig.text(0.5, 0.015,
             f"Media ± desviación típica entre {n_txt} semillas independientes. "
             "RTT: sin los 2 primeros minutos; PDR e incorporación: ejecución completa.\n"
             "«máx.»: media de los RTT máximos de cada semilla (ms).",
             ha="center", fontsize=7.5, color="#555555")
    fig.tight_layout(rect=[0, 0.12, 1, 0.96], w_pad=2)
    fig.savefig(out_dir / esc["fichero"], dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def figura_rssi(resumen, out_dir):
    base = -100  # las barras crecen desde aquí: más alta = señal más fuerte
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.8), sharey=True)
    fig.suptitle("RSSI medio por configuración (Cooja UDGM)", fontsize=12, fontweight="bold")
    for ax, esc in zip(axes, ESCENARIOS):
        filas = seleccionar(resumen, esc)
        xs = list(range(len(filas)))
        medias = [r["rssi_mean_dbm"] for r in filas]
        stds = [r["rssi_std_dbm"] for r in filas]
        ax.bar(xs, [m - base for m in medias], 0.55, bottom=base, yerr=stds, capsize=4,
               color=AZUL, error_kw={"ecolor": GRIS})
        for x, m, s in zip(xs, medias, stds):
            anotar(ax, x, m + s, f"{m:.2f}\n±{s:.2f}")
        estilo(ax, esc["corto"], xs, [esc["etiqueta"](v) for v in esc["valores"]], esc["eje_x"])
    axes[0].set_ylim(base, -45)
    axes[0].set_ylabel("RSSI (dBm)")
    fig.text(0.5, 0.02,
             "En UDGM el RSSI refleja la distancia configurada en la simulación, no un modelo de propagación real.\n"
             f"Eje truncado en {base} dBm. Media ± desviación típica entre semillas.",
             ha="center", fontsize=7.5, color="#555555")
    fig.tight_layout(rect=[0, 0.09, 1, 0.95])
    fig.savefig(out_dir / "fig4_rssi.png", dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description="Gráficas de la memoria")
    parser.add_argument("--in-dir", type=Path, default=Path("./resultados"),
                        help="Carpeta con los dos CSV")
    parser.add_argument("--out-dir", type=Path, default=Path("./graficas"),
                        help="Carpeta de salida de los PNG")
    args = parser.parse_args()

    resumen = leer_csv(args.in_dir / "resumen_por_configuracion.csv")
    semillas = leer_csv(args.in_dir / "resultados_por_semilla.csv")
    verificar_coherencia(resumen, semillas)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9,
                         "figure.facecolor": "white", "axes.facecolor": "white"})
    for esc in ESCENARIOS:
        figura_escenario(resumen, esc, args.out_dir)
    figura_rssi(resumen, args.out_dir)
    print(f"4 figuras guardadas en {args.out_dir}")


if __name__ == "__main__":
    main()
