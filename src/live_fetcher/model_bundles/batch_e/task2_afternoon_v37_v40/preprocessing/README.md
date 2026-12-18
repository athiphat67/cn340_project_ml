# Fitted preprocessing location

All fitted arrays are in the stock model NPZ, referenced by its JSON descriptor.
The inference loader uses allow_pickle=False. No runtime fit or feature selection.

- base_prep.parameters: signal mean/std, pixel mean/std (four arrays), fitted Train only.
- ADVANC spectral_scaler/context_scaler: 420 spectral /12 public dimensions.
- KBANK transfer_prep: fitted CNN spectral normalization.
- KBANK reducers[0]: spectral420 StandardScaler/PCA8, whitened.
- KBANK reducers[1]: CNN384 StandardScaler/PCA8, whitened.
- KBANK reducers[2]: peer68 StandardScaler/PCA6, whitened.
- KBANK reducers[3]: public20 StandardScaler (no PCA).
- Each KBANK reduced block is divided by sqrt(output dimension), then concatenated.
- RBF centers/gamma, classifier coefficient/intercept and three CNN states are fitted model parameters.

Missing native events keep their clock slots and mask; unavailable image pixels are zero after normalization.
Peer metadata uses a canonical150-minute10:00..12:30 grid. Missing prices are never interpolated.
Feature order and shape are in manifest.json and features.py; models.py applies these stored arrays.
Pass raw contract inputs to predict.py: do not normalize them twice.
