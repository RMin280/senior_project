# Google Air Quality vs EPA monitors

877 county-days, 41 counties, 2026-11-05 to 2026-12-02: Google's daily AQI at each county's center against AirNow's monitor-based county AQI (highest pollutant).

| Daily value from Google's hours | r | Mean diff | MAE | Within 10 | Same category |
|---|---|---|---|---|---|
| EPA daily method from concentrations (used) | 0.643 | +6.47 | 8.33 | 69.3% | 81.8% |
| Mean of Google's hourly US AQI | 0.568 | +3.92 | 9.47 | 64.8% | 82.7% |
| Median of Google's hourly US AQI | 0.55 | +3.81 | 9.72 | 62.6% | 80.2% |
| Max of Google's hourly US AQI | 0.567 | +9.68 | 11.11 | 56.3% | 70.7% |

Same main pollutant: 63.3%. Per-county r (EPA-style): median 0.674, range 0.089 to 0.953.

Google's AQI is a model estimate, not a measurement. It follows the monitors only loosely and reads a few points high, and its error against them is about the size of the forecast model's own error (MAE 8.3). Forecasts made from Google inputs should be expected to be less accurate than the test results, which used monitor data.
