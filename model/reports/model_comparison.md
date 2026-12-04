# Model Comparison

All models are scored on the same 42,960 county-days (2024-01-01 to 2026-11-04). Training data ends 2022-12-31. Settings were picked on 2023.

| Rank | Model | MAE | RMSE | Category accuracy | vs. persistence | MAE on unhealthy days (1006) | Train time |
| --: | :-- | --: | --: | --: | --: | --: | --: |
| 1 | LightGBM | 8.29 | 20.38 | 81.7% | +24.5% | 58.3 | 16.5s |
| 2 | Neural network (MLP) | 8.73 | 21.21 | 80.7% | +20.5% | 52.3 | 24.7s |
| 3 | SVM (RBF kernel) | 8.90 | 21.44 | 80.6% | +19.0% | 63.7 | 129.5s |
| 4 | Random forest | 8.96 | 20.65 | 79.9% | +18.4% | 57.4 | 12.5s |
| 5 | k-nearest neighbors | 9.49 | 21.26 | 79.2% | +13.6% | 63.1 | 7.9s |
| 6 | Ridge regression | 9.60 | 21.61 | 79.0% | +12.6% | 58.3 | 0.5s |
| 7 | Persistence | 10.98 | 26.59 | 77.0% | +0.0% | 54.6 | 0.0s |
| 8 | Seasonal average | 12.25 | 23.98 | 71.6% | -11.6% | 80.4 | 0.0s |

## What each model is

- **LightGBM**: Gradient-boosted trees: each tree fixes the previous trees' mistakes. Settings: `{"best_iteration": 2954}`.
- **Neural network (MLP)**: Two hidden layers (64, 32) trained with early stopping. Settings: `{"hidden_layer_sizes": [64, 32]}`.
- **SVM (RBF kernel)**: Support vector regression with a curved (RBF) kernel. Trained on a 20,000-row sample (cost grows with rows squared). Settings: `{"C": 50}`.
- **Random forest**: Hundreds of decision trees, each on a random slice of the data, averaged. Settings: `{"n_estimators": 200, "min_samples_leaf": 5}`.
- **k-nearest neighbors**: Finds the k most similar past days and averages what happened next. Settings: `{"n_neighbors": 25}`.
- **Ridge regression**: A straight-line (linear) combination of the features. Settings: `{"alpha": 0.1}`.
- **Persistence**: Tomorrow = today. The simplest possible forecast.
- **Seasonal average**: Average AQI for that county and month in the training years.
