import pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
root: Path = Path(__file__).resolve().parents[3] / "data" / "timeseries" / "rate"
def readv(p):
    df=pd.read_csv(p); 
    t=pd.to_numeric(df["time"],errors="coerce"); v=pd.to_numeric(df["value"],errors="coerce")
    m=t.notna()&v.notna(); return t[m].to_numpy(float),v[m].to_numpy(float)
t90,x90=readv(root/"smooth/90.csv"); t96,x96=readv(root/"noizy/96.csv")
d90=(t90-t90[0])/86400; d96=(t96-t96[0])/86400
fig,ax=plt.subplots(3,2,figsize=(15,9))
ax[0,0].plot(d90,x90,lw=0.4); ax[0,0].set_title("90 — FULL (you: smooth)"); ax[0,0].set_xlabel("days")
ax[0,1].plot(d96,x96,lw=0.4,color="C3"); ax[0,1].set_title("96 — FULL (you: noizy)"); ax[0,1].set_xlabel("days")
# one day overlay (day 5)
def day(t,x,dd):
    m=(t-t[0]>=dd*86400)&(t-t[0]<(dd+1)*86400); return (t[m]-t[m][0])/3600, x[m]
h,y=day(t90,x90,5); ax[1,0].plot(h,y,lw=0.6); ax[1,0].set_title("90 — one day"); ax[1,0].set_xlabel("hours")
h,y=day(t96,x96,5); ax[1,1].plot(h,y,lw=0.6,color="C3"); ax[1,1].set_title("96 — one day"); ax[1,1].set_xlabel("hours")
# 2-hour zoom
ax[2,0].plot(x90[8000:8120],lw=0.9,marker=".",ms=3); ax[2,0].set_title("90 — 2-hour zoom"); ax[2,0].set_xlabel("samples")
ax[2,1].plot(x96[8000:8120],lw=0.9,marker=".",ms=3,color="C3"); ax[2,1].set_title("96 — 2-hour zoom"); ax[2,1].set_xlabel("samples")
plt.tight_layout(); plt.savefig("_compare_90_96.png",dpi=80); print("saved _compare_90_96.png")
