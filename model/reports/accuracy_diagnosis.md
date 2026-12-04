# Why category accuracy is about 82%

Test 2024-01-01 to 2026-11-04 (44,075 county-days). Base model: MAE 8.32, accuracy 81.8%.

## 1. Misses happen at the category lines

| True AQI distance from nearest line (50, 100, ...) | Share of days | Accuracy |
| :-- | --: | --: |
| 0-5 AQI | 19.9% | 57.5% |
| 5-10 AQI | 20.7% | 75.7% |
| 10-20 AQI | 34.0% | 89.3% |
| 20-+ AQI | 25.4% | 95.5% |

74% of wrong-category days had a true AQI within 10 points of a line.

## 2. The ceiling for our error size

A model with exactly our error pattern scores 85.8%. Getting more accuracy means getting the AQI number closer:

| Average error (MAE) | Expected category accuracy |
| --: | --: |
| 8.3 (ours) | 85.8% |
| 6 | 89.2% |
| 4 | 92.5% |
| 2 | 96.0% |

## 3. Wind transport (upwind counties)

Adding the AQI of counties upwind (today's wind and tomorrow's wind): MAE 8.32 → 8.28, accuracy 81.8% → 81.9%. Rank of the new inputs by importance: upwind_aqi_today #20, upwind_aqi_tmrw_wind #10, upwind_minus_local #19.

## 4. Walk-forward backtest (retrain before each quarter)

| Quarter | County-days | MAE | Accuracy | Persistence accuracy |
| :-- | --: | --: | --: | --: |
| 2024Q1 | 3,906 | 6.78 | 85.0% | 80.2% |
| 2024Q2 | 3,902 | 10.31 | 78.7% | 72.5% |
| 2024Q3 | 3,946 | 9.83 | 77.6% | 73.9% |
| 2024Q4 | 3,968 | 7.20 | 84.6% | 78.7% |
| 2025Q1 | 3,919 | 9.59 | 82.8% | 77.4% |
| 2025Q2 | 3,889 | 8.81 | 82.2% | 76.9% |
| 2025Q3 | 3,887 | 8.54 | 79.0% | 75.8% |
| 2025Q4 | 3,856 | 6.69 | 84.6% | 80.8% |
| 2026Q1 | 3,602 | 7.04 | 83.3% | 79.3% |
| 2026Q2 | 4,001 | 8.24 | 81.5% | 74.7% |
| 2026Q3 | 3,791 | 8.20 | 80.1% | 76.9% |
| 2026Q4 | 1,408 | 7.73 | 84.4% | 79.9% |

By season (fixed split): Winter 86.0% (MAE 6.7), Spring 80.0% (MAE 9.6), Summer 79.7% (MAE 8.8), Fall 82.0% (MAE 7.9)
