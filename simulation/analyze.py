import csv, statistics as st, json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path(__file__).resolve().parent
with (BASE / "results.csv").open(newline="") as f:
    rows = list(csv.DictReader(f))
for r in rows:
    for k in r:
        if k.startswith("t_") or k in ("mbytes",):
            r[k] = float(r[k])
    r["files"] = int(r["files"]); r["victims"] = int(r["victims"])
sizes = ["small", "medium", "large"]
scen = ["delete_one", "corrupt_one", "delete_many", "backup_corrupt"]
def sel(**kw):
    return [r for r in rows if all(r[k] == v for k, v in kw.items())]
def ms(vals):
    return st.mean(vals), (st.stdev(vals) if len(vals) > 1 else 0.0)

out = {}
for s in sizes:
    pr = sel(size=s, mode="proposed")
    out[s] = dict(files=pr[0]["files"], mb=pr[0]["mbytes"],
                  backup=ms([r["t_backup"] for r in pr]), manifest=ms([r["t_manifest"] for r in pr]))
    for sc in scen:
        p = sel(size=s, scenario=sc, mode="proposed"); b = sel(size=s, scenario=sc, mode="baseline")
        out[s][sc] = dict(
            rec=ms([r["t_recovery"] for r in p]),
            bv=ms([r["t_backup_verify"] for r in p]), det=ms([r["t_detect"] for r in p]),
            res=ms([r["t_restore"] for r in p]), ver=ms([r["t_verify"] for r in p]),
            base_rec=ms([r["t_restore"] for r in b]),
            victims=p[0]["victims"],
            p_rep=sorted(set(r["reported"] for r in p)), p_act=sorted(set(r["actual"] for r in p)),
            b_rep=sorted(set(r["reported"] for r in b)), b_act=sorted(set(r["actual"] for r in b)),
            p_correct=sum(r["correct_verdict"] == "True" for r in p), b_correct=sum(r["correct_verdict"] == "True" for r in b), n=len(p))
json.dump(out, (BASE / "summary.json").open("w"), indent=1)
for s in sizes:
    print(s, out[s]["files"], out[s]["mb"], "backup %.3f±%.3f" % out[s]["backup"], "manifest %.3f±%.3f" % out[s]["manifest"])
    for sc in scen:
        d = out[s][sc]
        print("   %-15s rec %.3f±%.3f | bv %.3f det %.3f res %.3f ver %.3f | base %.3f | victims %d | P %s/%s ok %d | B %s/%s ok %d" % (
            sc, *d["rec"], d["bv"][0], d["det"][0], d["res"][0], d["ver"][0], d["base_rec"][0], d["victims"],
            d["p_rep"], d["p_act"], d["p_correct"], d["b_rep"], d["b_act"], d["b_correct"]))

C1, C2, C3, C4 = "#4e79a7", "#f28e2b", "#59a14f", "#e15759"
plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})

# Figure 7: backup time and recovery time vs dataset size
fig, ax = plt.subplots(figsize=(8, 4.2))
x = range(3); w = 0.2
labels = ["Small\n(%d files, %.0f MB)" % (out[s]["files"], out[s]["mb"]) for s in sizes]
series = [("Backup (rsync -a)", [out[s]["backup"] for s in sizes], "#9c9c9c"),
          ("Recovery: delete one", [out[s]["delete_one"]["rec"] for s in sizes], C1),
          ("Recovery: corrupt one", [out[s]["corrupt_one"]["rec"] for s in sizes], C2),
          ("Recovery: delete 10%", [out[s]["delete_many"]["rec"] for s in sizes], C3)]
for i, (name, vals, col) in enumerate(series):
    xs = [xi + (i - 1.5) * w for xi in x]
    ax.bar(xs, [v[0] for v in vals], w, yerr=[v[1] for v in vals], color=col, label=name, capsize=2, edgecolor="white")
labels = ["Small\n(%d files, %.0f MB)" % (out["small"]["files"], out["small"]["mb"]),
          "Medium\n(%d files, %.0f MB)" % (out["medium"]["files"], out["medium"]["mb"]),
          "Large\n(%d files, %.0f MB)" % (out["large"]["files"], out["large"]["mb"])]
ax.set_xticks(list(x)); ax.set_xticklabels(labels)
ax.set_yscale("log"); ax.set_ylabel("Time (seconds, log scale)")
from matplotlib.ticker import FuncFormatter
ax.yaxis.set_major_formatter(FuncFormatter(lambda v,p: ("%g" % v)))
ax.legend(frameon=False, fontsize=8.5, ncol=2, loc="upper left")
ax.grid(axis="y", alpha=0.3, which="both")
plt.tight_layout(); plt.savefig(BASE / "figure7_times.png", dpi=200, facecolor="white"); plt.close()

# Figure 8: breakdown of recovery time (delete one) per size
fig, ax = plt.subplots(figsize=(8, 3.6))
parts = [("Backup verification", "bv", C1), ("Damage detection", "det", C2), ("Restore (rsync)", "res", C3), ("Post-restore verification", "ver", C4)]
left = [0, 0, 0]
names = ["Small", "Medium", "Large"]
for name, key, col in parts:
    vals = [out[s]["delete_one"][key][0] for s in sizes]
    tot = [out[s]["delete_one"]["rec"][0] for s in sizes]
    pct = [v / t * 100 for v, t in zip(vals, tot)]
    ax.barh(names, pct, left=left, color=col, label=name, edgecolor="white")
    for i, (l, p) in enumerate(zip(left, pct)):
        if p > 6: ax.text(l + p / 2, i, "%.0f%%" % p, ha="center", va="center", color="white", fontsize=8.5)
    left = [l + p for l, p in zip(left, pct)]
ax.set_xlim(0, 100); ax.set_xlabel("Share of recovery time (%), delete-one scenario")
ax.invert_yaxis()
ax.legend(frameon=False, fontsize=8.5, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.28))
plt.tight_layout(); plt.savefig(BASE / "figure8_breakdown.png", dpi=200, facecolor="white"); plt.close()
print("charts ok")
