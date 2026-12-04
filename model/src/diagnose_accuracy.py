"""Why is exact-category accuracy stuck near 82%? Four checks.

1. Where the misses are: accuracy by how far the true AQI is from a category line.
2. Ceiling: what accuracy ANY model with our error size would get (simulation).
3. Wind transport: does the AQI of counties UPWIND of a county help? (the
   "pollution blows in" idea), compared with plain nearby counties.
4. Testing: walk-forward backtest (retrain each quarter, predict the next one)
   instead of one fixed split, plus accuracy by season.

Output: reports/accuracy_diagnosis.md / .json
Run:    python src/diagnose_accuracy.py      (~10 minutes)
"""
import json

import lightgbm as lgb
import numpy as np
import pandas as pd

from config import DATA_DIR, REPORTS_DIR, TRAIN_END, VAL_END, aqi_category_index
from features import build_features, feature_columns, load_raw

SEED = 0
UPWIND_KM = 300
PARAMS = dict(objective="l1", learning_rate=0.05, num_leaves=63, min_child_samples=50,
              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, verbose=-1,
              random_state=SEED)
CUTS = np.array([50, 100, 150, 200, 300])


def cat_acc(y, p):
    return float(np.mean(aqi_category_index(y) == aqi_category_index(p)))


def add_wind_features(df: pd.DataFrame) -> pd.DataFrame:
    """Upwind AQI: neighbours weighted by how directly the wind blows from them."""
    counties = pd.read_csv(DATA_DIR / "counties.csv").set_index("county_code")
    codes = counties.index.to_numpy()
    lat, lon = np.radians(counties["lat"].to_numpy()), np.radians(counties["lon"].to_numpy())
    dlat, dlon = lat[None] - lat[:, None], lon[None] - lon[:, None]
    dist = 6371 * 2 * np.arcsin(np.sqrt(np.sin(dlat / 2) ** 2 + np.cos(lat[:, None])
                                        * np.cos(lat[None]) * np.sin(dlon / 2) ** 2))
    # Compass bearing from county i to neighbour j (0 = north, clockwise)
    bearing = np.degrees(np.arctan2(np.sin(dlon) * np.cos(lat[None]),
                                    np.cos(lat[:, None]) * np.sin(lat[None])
                                    - np.sin(lat[:, None]) * np.cos(lat[None]) * np.cos(dlon))) % 360
    near = (dist < UPWIND_KM) & (dist > 0)
    idx = {c: i for i, c in enumerate(codes)}

    cc = df["county_code"].astype(int)
    wide = df.assign(cc=cc).pivot_table(index="date", columns="cc", values="aqi_today") \
        .reindex(columns=codes)
    out = {"upwind_aqi_today": [], "upwind_aqi_tmrw_wind": [], "nearby_aqi_mean": []}
    rows = df.assign(cc=cc)
    for wind_col, name in (("wind_direction_10m_dominant", "upwind_aqi_today"),
                           ("wx_tmrw_wind_dir", "upwind_aqi_tmrw_wind")):
        vals = np.full(len(rows), np.nan)
        for k, (d, c, w) in enumerate(zip(rows["date"], rows["cc"], rows[wind_col])):
            if np.isnan(w) or d not in wide.index or c not in idx:
                continue
            i = idx[c]
            aqi = wide.loc[d].to_numpy()
            # wind direction = where the wind comes FROM; weight neighbours lying that way
            align = np.cos(np.radians(bearing[i] - w))
            wgt = np.where(near[i] & (align > 0.5) & ~np.isnan(aqi), align / dist[i], 0)
            if wgt.sum() > 0:
                vals[k] = np.nansum(wgt * np.nan_to_num(aqi)) / wgt.sum()
        out[name] = vals
    df = df.copy()
    df["upwind_aqi_today"] = out["upwind_aqi_today"]
    df["upwind_aqi_tmrw_wind"] = out["upwind_aqi_tmrw_wind"]
    df["upwind_minus_local"] = df["upwind_aqi_today"] - df["aqi_today"]
    return df


def fit_predict(tr, va, te, feats):
    m = lgb.LGBMRegressor(n_estimators=2000, **PARAMS)
    m.fit(tr[feats], tr["target"], eval_X=(va[feats],), eval_y=(va["target"],),
          callbacks=[lgb.early_stopping(100, verbose=False)])
    return m.predict(te[feats]), m


def main():
    aqi, weather = load_raw()
    df = build_features(aqi, weather)
    # tomorrow's raw wind direction, for the upwind-at-forecast-time feature
    df["wx_tmrw_wind_dir"] = df.groupby("county_code", observed=True)[
        "wind_direction_10m_dominant"].shift(-1)
    df = df[df["target"].notna()].copy()
    feats = feature_columns(df)
    feats = [f for f in feats if f != "wx_tmrw_wind_dir"]

    tr = df[df["date"] <= TRAIN_END]
    va = df[(df["date"] > TRAIN_END) & (df["date"] <= VAL_END)]
    te = df[df["date"] > VAL_END]
    y = te["target"].to_numpy()
    print("  base model")
    p, _ = fit_predict(tr, va, te, feats)
    res = {"test": [str(te.date.min().date()), str(te.date.max().date())], "n_test": len(te)}
    res["base"] = {"mae": float(np.mean(np.abs(p - y))), "accuracy": cat_acc(y, p)}

    # 1. accuracy by distance from the nearest category line
    dist_line = np.min(np.abs(y[:, None] - CUTS[None]), axis=1)
    bands = [(0, 5), (5, 10), (10, 20), (20, 1e9)]
    res["by_distance_from_line"] = [
        {"band": f"{lo}-{hi if hi < 1e9 else '+'}", "share_of_days": float(np.mean((dist_line >= lo) & (dist_line < hi))),
         "accuracy": cat_acc(y[(dist_line >= lo) & (dist_line < hi)], p[(dist_line >= lo) & (dist_line < hi)])}
        for lo, hi in bands]
    near_line = dist_line < 10
    wrong = aqi_category_index(y) != aqi_category_index(p)
    res["share_of_misses_within_10_of_a_line"] = float(np.mean(near_line[wrong]))

    # 2. ceiling: truth + our own error pattern (shuffled), many times
    rng = np.random.default_rng(SEED)
    resid = p - y
    sims = [cat_acc(y, y + rng.permutation(resid)) for _ in range(20)]
    res["ceiling_same_error_size"] = float(np.mean(sims))
    for target_mae in (6, 4, 2):
        scale = target_mae / np.mean(np.abs(resid))
        res[f"accuracy_if_mae_{target_mae}"] = float(np.mean(
            [cat_acc(y, y + rng.permutation(resid) * scale) for _ in range(10)]))

    # 3. wind transport features
    print("  upwind features")
    dfw = add_wind_features(df)
    trw = dfw[dfw["date"] <= TRAIN_END]
    vaw = dfw[(dfw["date"] > TRAIN_END) & (dfw["date"] <= VAL_END)]
    tew = dfw[dfw["date"] > VAL_END]
    wind_feats = feats + ["upwind_aqi_today", "upwind_aqi_tmrw_wind", "upwind_minus_local"]
    pw, mw = fit_predict(trw, vaw, tew, wind_feats)
    imp = pd.Series(mw.booster_.feature_importance("gain"), index=wind_feats)
    res["with_upwind"] = {"mae": float(np.mean(np.abs(pw - y))), "accuracy": cat_acc(y, pw),
                          "upwind_feature_rank": {f: int((imp > imp[f]).sum()) + 1
                                                  for f in wind_feats if f.startswith("upwind")}}

    # 4. walk-forward backtest: train on everything before each quarter, test on it
    print("  walk-forward backtest")
    quarters = pd.period_range("2024Q1", te["date"].max().to_period("Q"), freq="Q")
    wf = []
    for q in quarters:
        start, end = q.start_time, q.end_time
        t_tr = df[df["date"] < start - pd.Timedelta(days=365)]
        t_va = df[(df["date"] >= start - pd.Timedelta(days=365)) & (df["date"] < start)]
        t_te = df[(df["date"] >= start) & (df["date"] <= end)]
        if len(t_te) == 0:
            continue
        pq, _ = fit_predict(t_tr, t_va, t_te, feats)
        yq = t_te["target"].to_numpy()
        wf.append({"quarter": str(q), "n": int(len(t_te)), "mae": float(np.mean(np.abs(pq - yq))),
                   "accuracy": cat_acc(yq, pq),
                   "persistence_accuracy": cat_acc(yq[~np.isnan(t_te["aqi_today"])],
                                                   t_te["aqi_today"].dropna().to_numpy())})
    res["walk_forward"] = wf
    season = te["date"].dt.month.map({12: "Winter", 1: "Winter", 2: "Winter", 3: "Spring", 4: "Spring",
                                      5: "Spring", 6: "Summer", 7: "Summer", 8: "Summer",
                                      9: "Fall", 10: "Fall", 11: "Fall"}).to_numpy()
    res["by_season"] = {s: {"accuracy": cat_acc(y[season == s], p[season == s]),
                            "mae": float(np.mean(np.abs(p - y)[season == s]))}
                        for s in ("Winter", "Spring", "Summer", "Fall")}

    (REPORTS_DIR / "accuracy_diagnosis.json").write_text(json.dumps(res, indent=2))
    write_report(res)
    print((REPORTS_DIR / "accuracy_diagnosis.md").read_text(encoding="utf-8"))


def write_report(r):
    L = ["# Why category accuracy is about 82%", "",
         f"Test {r['test'][0]} to {r['test'][1]} ({r['n_test']:,} county-days). "
         f"Base model: MAE {r['base']['mae']:.2f}, accuracy {r['base']['accuracy']:.1%}.", "",
         "## 1. Misses happen at the category lines", "",
         "| True AQI distance from nearest line (50, 100, ...) | Share of days | Accuracy |",
         "| :-- | --: | --: |"]
    for b in r["by_distance_from_line"]:
        L.append(f"| {b['band']} AQI | {b['share_of_days']:.1%} | {b['accuracy']:.1%} |")
    L += ["", f"{r['share_of_misses_within_10_of_a_line']:.0%} of wrong-category days had a true AQI "
          "within 10 points of a line.", "",
          "## 2. The ceiling for our error size", "",
          f"A model with exactly our error pattern scores {r['ceiling_same_error_size']:.1%}. "
          "Getting more accuracy means getting the AQI number closer:", "",
          "| Average error (MAE) | Expected category accuracy |", "| --: | --: |",
          f"| {r['base']['mae']:.1f} (ours) | {r['ceiling_same_error_size']:.1%} |"]
    for m in (6, 4, 2):
        L.append(f"| {m} | {r[f'accuracy_if_mae_{m}']:.1%} |")
    w = r["with_upwind"]
    L += ["", "## 3. Wind transport (upwind counties)", "",
          f"Adding the AQI of counties upwind (today's wind and tomorrow's wind): MAE "
          f"{r['base']['mae']:.2f} → {w['mae']:.2f}, accuracy {r['base']['accuracy']:.1%} → "
          f"{w['accuracy']:.1%}. Rank of the new inputs by importance: "
          + ", ".join(f"{k} #{v}" for k, v in w["upwind_feature_rank"].items()) + ".", "",
          "## 4. Walk-forward backtest (retrain before each quarter)", "",
          "| Quarter | County-days | MAE | Accuracy | Persistence accuracy |",
          "| :-- | --: | --: | --: | --: |"]
    for q in r["walk_forward"]:
        L.append(f"| {q['quarter']} | {q['n']:,} | {q['mae']:.2f} | {q['accuracy']:.1%} | "
                 f"{q['persistence_accuracy']:.1%} |")
    L += ["", "By season (fixed split): " + ", ".join(
        f"{s} {v['accuracy']:.1%} (MAE {v['mae']:.1f})" for s, v in r["by_season"].items()), ""]
    (REPORTS_DIR / "accuracy_diagnosis.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
