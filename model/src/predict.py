"""Make next-day AQI forecasts with the trained model.

Backend usage:
    from predict import load_model, forecast
    bundle = load_model()
    forecast(bundle, feature_rows)   # rows built by features.build_features

    latest_forecasts(bundle, aqi, weather, today, complete_through)  # tomorrow, per county

Run directly to forecast tomorrow (Central time) for every county with data through
yesterday:
    python src/predict.py
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import joblib
import pandas as pd

from config import ARTIFACTS_DIR, aqi_category
from features import build_features, load_raw


def load_model(path=ARTIFACTS_DIR / "model.joblib"):
    return joblib.load(path)


def forecast(bundle, rows: pd.DataFrame) -> pd.DataFrame:
    """rows: one feature row per county for 'today'. Returns tomorrow's forecast."""
    pred = bundle["model"].predict(rows[bundle["features"]],
                                   num_iteration=bundle["best_iteration"])
    errs = bundle["expected_error_by_county"]
    out = pd.DataFrame({
        "county_code": rows["county_code"].astype(int).to_numpy(),
        "county_name": rows["county_name"].to_numpy(),
        "forecast_date": (rows["date"] + pd.Timedelta(days=1)).dt.date.to_numpy(),
        "predicted_aqi": pred.round().astype(int),
    })
    out["category"] = out["predicted_aqi"].map(aqi_category)
    out["expected_error"] = out["county_code"].map(
        lambda c: errs.get(str(c), bundle["overall_expected_error"]))
    return out


CENTRAL = ZoneInfo("America/Chicago")
# Enough history for every feature (the longest is the 30-day mean) without rebuilding
# features for the whole archive each time the forecasts are refreshed
HISTORY_DAYS = 60
COLUMNS = ["county_code", "county_name", "forecast_date", "predicted_aqi", "category",
           "expected_error"]


def central_today():
    """Today's Texas (Central) calendar day."""
    return datetime.now(timezone.utc).astimezone(CENTRAL).date()


def latest_forecasts(bundle, aqi, weather, today, complete_through=None, names=None):
    """Tomorrow's (today + 1) forecast for every county whose newest COMPLETE day is
    today or yesterday; other counties' monitors stopped reporting, and a forecast from
    their old data would be for a past date.

    complete_through: the last day whose rows are complete (default: today). Pass
    yesterday when today's row is a partial day (Google's live data), so the model never
    reads a morning-only AQI as "today" (it was trained on complete EPA days).

    When the newest complete day is yesterday, the model is chained: it forecasts today
    from yesterday, then tomorrow from that forecast. The forecast_date is therefore
    never earlier than tomorrow. expected_error is the one-day error, so it understates
    the error of those two-step forecasts a little.

    names: {county_code: county_name}; defaults to aqi's county_name column.
    """
    today = pd.Timestamp(today).normalize()
    tomorrow = today + pd.Timedelta(days=1)
    complete_through = min(pd.Timestamp(complete_through or today).normalize(), today)
    a = aqi[(aqi["date"] <= complete_through) & aqi["aqi"].notna()]
    newest = a.groupby("county_code", observed=True)["date"].max()
    keep = newest.index[newest >= today - pd.Timedelta(days=1)]
    a = a[a["county_code"].isin(keep)
          & (a["date"] > complete_through - pd.Timedelta(days=HISTORY_DAYS))]
    if a.empty:
        return pd.DataFrame(columns=COLUMNS)
    if names is None:
        names = (a.dropna(subset=["county_name"]).groupby("county_code", observed=True)
                 ["county_name"].last() if "county_name" in a else {})
    names = {int(k): v for k, v in dict(names).items()}

    done = []
    for _ in range(2):  # at most two steps: yesterday -> today -> tomorrow
        feats = build_features(a, weather)
        rows = feats[feats["aqi"].notna()].groupby("county_code", observed=True).tail(1)
        rows = rows.assign(county_name=rows["county_code"].astype(int).map(names))
        fc = forecast(bundle, rows)
        ready = fc["forecast_date"] >= tomorrow.date()
        done.append(fc[ready])
        if ready.all():
            break
        # Use the forecast for today as today's AQI, then forecast tomorrow from it
        pending = fc.loc[~ready].set_index("county_code")["predicted_aqi"]
        last = a.groupby("county_code", observed=True).tail(1)
        last = last[last["county_code"].astype(int).isin(pending.index)]
        step = last.assign(date=today, aqi=last["county_code"].astype(int).map(pending)
                           .to_numpy())
        a = pd.concat([a[a["county_code"].astype(int).isin(pending.index)], step],
                      ignore_index=True)
    return pd.concat(done, ignore_index=True)[COLUMNS]


def main():
    aqi, weather = load_raw()
    today = central_today()
    # The newest day may still be in progress, so forecast from the days before today
    out = latest_forecasts(load_model(), aqi, weather, today,
                           complete_through=today - timedelta(days=1))
    if out.empty:
        print(f"No county has complete data through {today - timedelta(days=1)}: "
              "run the data sync first.")
    else:
        print(out.to_string(index=False))


if __name__ == "__main__":
    main()
