"""Task 3 v8 diagnostic: is v7's hybrid-vs-F0-linear loss the image, or the network?

v7 H3 compares hybrid V-C (CNN + number branch) with F0-linear (OLS). If a network fed only the
numbers also loses to OLS, the -0.15% on dev says nothing about the image. Two networks, same
training as v7 E9 (AdamW, early stopping on inner-val, 4 dev folds x 10 seeds):

    nn_numbers  hybrid minus the CNN: Dense 16 -> Dense 32 -> dropout 0.5 -> 1
    nn_linear   one Linear(9, 1) layer, so only the training procedure differs from OLS

Dev only, reads v7 M0/M1 artifacts, writes nothing under v7. Lambda follows v7 E5-a (grid capped at
0.2) so rows compare with the v7 M1 table; `lambda_1` is the unshrunk sensitivity.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.checks.nn_numbers_check --run-id v8-nncheck-YYYYMMDD-a
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import yaml
from torch import nn

from src.task3.versions7.pipeline.m0 import block_indices
from src.task3.versions7.pipeline.m1 import (Grid, compare, demeaned, estimate_lambda, fold_rows, load_data,
                                             ols_f0)

V7_CONFIG = Path("src/task3/versions7/configs/m1.yaml")
V7_M1 = Path("artifacts/task3/v7/v7-m1-20261018-a/m1")


def make_net(kind: str, n: int) -> nn.Module:
    if kind == "nn_linear":
        return nn.Linear(n, 1)
    return nn.Sequential(nn.Linear(n, 16), nn.LeakyReLU(), nn.Linear(16, 32), nn.LeakyReLU(),
                         nn.Dropout(0.5), nn.Linear(32, 1))


def fit_predict(data: dict, rows: dict, kind: str, seed: int, cfg: dict) -> pd.DataFrame:
    """v7 m1.fit_predict without the image: same scaling, loss, optimiser and early stopping."""
    x_all, y = data["numbers"], data["frame"]["y_adj"].to_numpy(dtype=np.float64)
    tr = rows["inner_train"]
    mu, sd, y_scale = x_all[tr].mean(axis=0), x_all[tr].std(axis=0) + 1e-8, float(y[tr].std())
    prep = lambda i: (torch.as_tensor((x_all[i] - mu) / sd, dtype=torch.float32),
                      torch.as_tensor(y[i] / y_scale, dtype=torch.float32))
    (x_tr, y_tr), (x_va, y_va) = prep(tr), prep(rows["inner_val"])
    torch.manual_seed(seed)
    net = make_net(kind, x_all.shape[1])
    opt = torch.optim.AdamW(net.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    loss_fn, gen = nn.MSELoss(), torch.Generator().manual_seed(seed)
    best, best_state, best_epoch = float("inf"), copy.deepcopy(net.state_dict()), 0
    for epoch in range(cfg["max_epochs"]):
        net.train()
        order = torch.randperm(len(y_tr), generator=gen)
        for start in range(0, len(order), cfg["batch_size"]):
            b = order[start:start + cfg["batch_size"]]
            opt.zero_grad()
            loss_fn(net(x_tr[b]).squeeze(1), y_tr[b]).backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            val = float(loss_fn(net(x_va).squeeze(1), y_va))
        if val < best:
            best, best_state, best_epoch = val, copy.deepcopy(net.state_dict()), epoch
        elif epoch - best_epoch >= cfg["patience"]:
            break
    net.load_state_dict(best_state)
    net.eval()
    idx = np.concatenate([rows["train"], rows["val"]])
    with torch.no_grad():
        y_hat = net(prep(idx)[0]).squeeze(1).numpy().astype(np.float64) * y_scale
    return pd.DataFrame({"row": idx, "split": np.where(np.arange(len(idx)) < len(rows["train"]), "train", "val"),
                         "y_hat": y_hat, "best_epoch": best_epoch})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)

    config = yaml.safe_load(V7_CONFIG.read_text())
    out = Path("artifacts/task3/v8") / args.run_id / "nn_numbers_check"
    out.mkdir(parents=True, exist_ok=False)
    data = load_data(config)
    folds = json.loads(Path(config["population"]["fold_manifest"]).read_text())["folds"]
    rows = {f["fold_id"]: fold_rows(data["frame"], f, config["inner_split"]) for f in folds}
    grid = Grid(data["frame"], folds, config["symbols"])
    st, rho = config["stats"], config["xd"]["rho"]
    boot = block_indices(grid.fold.size, st["block"], st["resamples"], st["seed"])
    target = data["frame"]["y_adj"].to_numpy()[grid.idx]

    x = {"f0_linear": ols_f0(data, rows, grid)[0]}
    v7 = pd.read_parquet(V7_M1 / "predictions_train_a.parquet")
    hyb = v7[(v7["kind"] == "hybrid") & (v7["variant"] == "C")]
    x["hybrid_C"] = demeaned(hyb.groupby(["fold", "row", "split"], as_index=False)["y_hat"].mean(), grid)
    epochs = {}
    for kind in ("nn_numbers", "nn_linear"):
        parts = []
        for fold, r in rows.items():
            for seed in config["seeds"]:
                parts.append(fit_predict(data, r, kind, seed, config["train"]).assign(fold=fold, seed=seed))
                print(f"{kind} fold {fold} seed {seed}: best epoch {parts[-1]['best_epoch'].iat[0]}", flush=True)
        pred = pd.concat(parts, ignore_index=True)
        pred.to_parquet(out / f"predictions_{kind}.parquet", index=False)
        epochs[kind] = float(pred.groupby(["fold", "seed"])["best_epoch"].first().mean())
        x[kind] = demeaned(pred.groupby(["fold", "row", "split"], as_index=False)["y_hat"].mean(), grid)

    b0xd = grid.log_loss(grid.price(0.0, rho)).mean(axis=0)
    result = {"mean_best_epoch": epochs, "models": {}}
    losses = {}
    for name, xm in x.items():
        lam = estimate_lambda(xm, target, st, config["lambda_grid"])
        entry = {"sd_y_hat": float(xm.std()), "corr_y": float(np.corrcoef(xm.ravel(), target.ravel())[0, 1]),
                 "slope": lam["slope"], "slope_ci95": lam["slope_ci95"], "lambda": lam["lambda"]}
        for tag, l in (("lambda_e5a", lam["lambda"]), ("lambda_1", 1.0)):
            loss = grid.log_loss(grid.price(l * xm, rho)).mean(axis=0)
            losses[(name, tag)] = loss
            entry[f"{tag}_vs_b0xd"] = compare(loss, b0xd, st, boot)
        result["models"][name] = entry
    result["vs_f0_linear"] = {f"{name}_{tag}": compare(losses[(name, tag)], losses[("f0_linear", tag)], st, boot)
                              for name in x if name != "f0_linear" for tag in ("lambda_e5a", "lambda_1")}
    # the clean image effect: hybrid against the same network without the CNN branch
    result["hybrid_C_vs_nn_numbers"] = {tag: compare(losses[("hybrid_C", tag)], losses[("nn_numbers", tag)], st, boot)
                                        for tag in ("lambda_e5a", "lambda_1")}

    # self-check: the OLS and hybrid rows must reproduce the accepted v7 M1 table (skill vs B0+XD, pooled)
    v7_table = pd.read_csv(V7_M1 / "decomposition.csv").query("scope == 'pooled'").set_index("model")
    for name in ("f0_linear", "hybrid_C"):
        got = result["models"][name]["lambda_e5a_vs_b0xd"]["skill_pct"]
        assert np.isclose(got, v7_table.loc[name, "vs_b0xd_skill_pct"], atol=1e-9), (name, got)
    (out / "summary.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
