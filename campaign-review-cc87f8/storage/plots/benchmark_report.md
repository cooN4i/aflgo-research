# DGF Benchmark: Statistical Evaluation & Experimental Report

Generated: 2026-12-24 01:25:32

## 1. Executive Summary & Raw Metrics Across All Fuzzers (Reachability TTT vs. Exposure TTE)

| Target | Fuzzer | Role | Trials | Reach Rate | Med TTT (s) | IQR TTT | Med ETT | Trigger Rate | Med TTE (s) | IQR TTE | Med ETE |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `sql012` | `aflgo_orig` | Vanilla Baseline | 5 | **0.0%** | N/A | N/A | N/A | **0.0%** | N/A | N/A | N/A |
| `sql012` | `aflgo_mod` | Proposed (Ours) | 5 | **0.0%** | N/A | N/A | N/A | **0.0%** | N/A | N/A | N/A |
| `pdf002` | `aflgo_orig` | Vanilla Baseline | 5 | **20.0%** | 4693.8 | N/A | 116,500 | **20.0%** | 4693.8 | N/A | 116,500 |
| `pdf002` | `aflgo_mod` | Proposed (Ours) | 5 | **0.0%** | N/A | N/A | N/A | **0.0%** | N/A | N/A | N/A |
| `mp3gain` | `aflgo_orig` | Vanilla Baseline | 5 | **100.0%** | 30.0 | 0.0 | 5,154 | **100.0%** | 113.1 | 128.0 | 5,811 |
| `mp3gain` | `aflgo_mod` | Proposed (Ours) | 5 | **100.0%** | 89.6 | 59.4 | 5,950 | **100.0%** | 89.6 | 59.4 | 5,950 |
| `sql002` | `aflgo_orig` | Vanilla Baseline | 5 | **100.0%** | 30.0 | 0.0 | 96 | **100.0%** | 15286.0 | 8961.0 | 1,051,393 |
| `sql002` | `aflgo_mod` | Proposed (Ours) | 5 | **100.0%** | 30.0 | 0.0 | 96 | **100.0%** | 26661.7 | 9823.5 | 2,094,752 |
| `lua004` | `aflgo_orig` | Vanilla Baseline | 5 | **80.0%** | 12523.4 | 11985.6 | 1,116,540 | **80.0%** | 12523.4 | 11985.6 | 1,116,540 |
| `lua004` | `aflgo_mod` | Proposed (Ours) | 5 | **60.0%** | 32657.0 | 15223.8 | 2,874,715 | **60.0%** | 32657.0 | 15223.8 | 2,874,715 |

## 2. Comparative Evaluation: Proposed `aflgo_mod` vs. All Competitors

| Target | Compared Baseline | Baseline Role | Reach Speedup (TTT) | Trigger Speedup (TTE) | Mann-Whitney $p$ (TTE) | Vargha-Delaney $\hat{A}_{12}$ | Statistical Significance |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `sql012` | `aflgo_orig` | Direct Ancestor (Ablation) | **N/A** | **N/A** | 1.0000 | **0.500** | Inconclusive ($p \ge 0.05$) (Equivalent) |
| `pdf002` | `aflgo_orig` | Direct Ancestor (Ablation) | **N/A** | **N/A** | 0.4237 | **0.600** | Inconclusive ($p \ge 0.05$) (Competitor Superior) |
| `mp3gain` | `aflgo_orig` | Direct Ancestor (Ablation) | **0.34x** | **1.26x** | 1.0000 | **0.520** | Inconclusive ($p \ge 0.05$) (Competitor Superior) |
| `sql002` | `aflgo_orig` | Direct Ancestor (Ablation) | **1.00x** | **0.57x** | 0.2222 | **0.760** | Inconclusive ($p \ge 0.05$) (Competitor Superior) |
| `lua004` | `aflgo_orig` | Direct Ancestor (Ablation) | **0.38x** | **0.38x** | 0.3976 | **0.680** | Inconclusive ($p \ge 0.05$) (Competitor Superior) |