import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import Normalize
from matplotlib.patches import Patch


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "benchmark_results_2026-12-06.csv"
OUT = ROOT / "graphs_2026-12-06"
OUT.mkdir(exist_ok=True)

FUZZERS = ["aflgo_mod", "aflgo_orig", "dafl", "fishfuzz", "windranger"]
FUZZER_LABELS = ["AFLGo Mod", "AFLGo Orig", "DAFL", "FishFuzz*", "WindRanger"]
TARGETS = ["mp3gain", "pdf002", "lua004", "sql002", "sql012"]
LIMIT_HOURS = 12

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "axes.titlesize": 17,
    "axes.titleweight": "bold",
    "figure.facecolor": "#f8fafc",
    "axes.facecolor": "#ffffff",
    "savefig.facecolor": "#f8fafc",
})

with DATA.open(encoding="utf-8-sig", newline="") as handle:
    results = {(row["fuzzer"], row["target"]): row for row in csv.DictReader(handle)}


def hours(fuzzer, target, metric):
    value = results[(fuzzer, target)][metric]
    return np.nan if value in ("", "null", None) else float(value) / 3600


def duration_label(value):
    if np.isnan(value):
        return "—"
    total = round(value * 3600)
    if total < 3600:
        return f"{total // 60}м {total % 60:02d}с"
    return f"{total // 3600}ч {(total % 3600) // 60:02d}м"


def heatmap(metric, title, subtitle, filename):
    values = np.array([[hours(f, t, metric) for f in FUZZERS] for t in TARGETS])
    shown = np.ma.masked_invalid(values)
    cmap = plt.get_cmap("RdYlGn_r").copy()
    cmap.set_bad("#e2e8f0")
    fig, ax = plt.subplots(figsize=(12.8, 7.2))
    fig.subplots_adjust(left=0.105, right=0.875, top=0.80, bottom=0.16)
    image = ax.imshow(shown, cmap=cmap, norm=Normalize(0, LIMIT_HOURS), aspect="auto")
    ax.set_xticks(range(len(FUZZERS)), FUZZER_LABELS)
    ax.set_yticks(range(len(TARGETS)), TARGETS)
    ax.tick_params(length=0, pad=10)
    ax.xaxis.tick_top()
    for edge in np.arange(-0.5, 5, 1):
        ax.axhline(edge, color="white", linewidth=4)
        ax.axvline(edge, color="white", linewidth=4)
    for row in range(5):
        for col in range(5):
            value = values[row, col]
            ax.text(col, row, duration_label(value), ha="center", va="center",
                    fontsize=12, weight="bold", color="#172033")
    fig.suptitle(title, x=0.105, y=0.975, ha="left", color="#0f172a", fontsize=18, weight="bold")
    fig.text(0.105, 0.915, subtitle, color="#475569", fontsize=11)
    bar = fig.colorbar(image, ax=ax, shrink=0.76, pad=0.025)
    bar.set_label("Часы до события · меньше = быстрее", labelpad=13)
    fig.text(0.105, 0.06,
             "— = событие не зарегистрировано за 12 часов. Один повтор на пару.  * FishFuzz собран в режиме покрытия conly.",
             fontsize=9.5, color="#475569")
    fig.savefig(OUT / filename, dpi=190)
    return fig


def comparison():
    fig, axes = plt.subplots(1, 2, figsize=(15, 7.6), sharey=True)
    fig.subplots_adjust(left=0.105, right=0.975, top=0.82, bottom=0.20, wspace=0.10)
    colors = {"aflgo_mod": "#0f766e", "aflgo_orig": "#ea580c"}
    labels = {"aflgo_mod": "AFLGo Mod", "aflgo_orig": "AFLGo Orig"}
    for ax, metric, title in zip(axes, ("ttt", "tte"), ("Достижение цели · TTT", "Срабатывание ошибки · TTE")):
        for index, target in enumerate(TARGETS):
            for fuzzer, offset in (("aflgo_mod", -0.18), ("aflgo_orig", 0.18)):
                value = hours(fuzzer, target, metric)
                y = index + offset
                if np.isnan(value):
                    ax.barh(y, LIMIT_HOURS, height=0.3, facecolor="#f1f5f9",
                            edgecolor="#94a3b8", hatch="////", linewidth=0.8)
                    ax.text(11.65, y, "нет", ha="right", va="center", color="#475569", fontsize=9)
                else:
                    ax.barh(y, value, height=0.3, color=colors[fuzzer])
                    ax.text(min(value + 0.12, 11.6), y, duration_label(value),
                            ha="left" if value < 10.6 else "right", va="center",
                            color="#172033", fontsize=9)
        ax.set_yticks(range(5), TARGETS)
        ax.set_xlim(0, 12.2)
        ax.set_xlabel("Часы · меньше = быстрее")
        ax.set_title(title, loc="left", pad=17)
        ax.grid(axis="x", color="#e2e8f0", linewidth=0.8)
        ax.set_axisbelow(True)
        for spine in ax.spines.values():
            spine.set_visible(False)
    axes[0].invert_yaxis()
    fig.suptitle("AFLGo Mod и оригинал: один повтор, лимит 12 часов", x=0.105,
                 y=0.98, ha="left", fontsize=18, weight="bold", color="#0f172a")
    fig.legend(handles=[Patch(color=colors[f], label=labels[f]) for f in colors] +
               [Patch(facecolor="#f1f5f9", edgecolor="#94a3b8", hatch="////", label="не зарегистрировано")],
               loc="lower center", ncol=3, bbox_to_anchor=(0.5, 0.085), frameon=False)
    fig.text(0.105, 0.035, "Штриховка показывает отсутствие события; её длина обозначает лимит попытки, а не измеренное время.",
             fontsize=9.5, color="#475569")
    fig.savefig(OUT / "aflgo_comparison.png", dpi=190)
    return fig


figures = [
    heatmap("ttt", "Когда фаззер достиг цели", "TTT · время до первого подтверждённого достижения целевого блока", "ttt_heatmap.png"),
    heatmap("tte", "Когда сработала ошибка", "TTE · время до первого подтверждённого срабатывания уязвимости", "tte_heatmap.png"),
    comparison(),
]
with PdfPages(OUT / "benchmark_results.pdf") as pdf:
    for figure in figures:
        pdf.savefig(figure)
        plt.close(figure)

print(f"Created {len(figures)} charts in {OUT}")
