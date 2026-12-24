# DES Macro-Step Refinement Equivalence (MSRE) Testing

Replication package for the paper "Cross-Formalism Behavioral Equivalence Testing of Discrete-Event Simulation Models via Abstract State Machines". It tests **macro-step refinement equivalence** across three discrete-event simulation (DES) formalisms, namely Event Graph (EG), Activity Cycle Diagram (ACD), and DEVS.

Each formalism encodes the same queueing network as a SimASM program, which is an Abstract State Machine. The MSRE tester runs two such programs under the same random seed and compares their observable labels at every alignment state, that is, each time all processing at one simulation time is complete. A test over a finite horizon and a finite set of seeds is evidence of equivalence. It is not a proof.

## Contents

```
des_msre_equivalence_project/
├── requirements.txt            simasm==0.9.1
│
├── input/                      JSON model specifications, one per model and formalism
│   ├── tandem/ feedback/ fork_join/ hybrid/     the 36 benchmark configurations of the paper
│   ├── extended/               merge-line (ml) and queue-threshold feedback (qf) benchmarks
│   ├── controls/               perturbed merge-line specifications of the priority control
│   └── warehouse/              a further example, not used in the paper
│
├── models/                     SimASM models generated from input/ by the converters
│   ├── eg/  acd/  devs/        one folder per formalism, same subfolders as input/
│
├── configs/                    MSRE test configurations (one seed, horizon 100, for quick runs)
│   ├── eg_acd/  eg_devs/  acd_devs/             the three formalism pairs
│   ├── extended/               extended benchmarks
│   └── controls/               negative controls
│
├── results/                    Results reported in the paper (30 seeds, horizon 500)
│   ├── eg_acd/  eg_devs/  acd_devs/             benchmark results
│   ├── extended/               extended benchmarks and their exercise counts
│   ├── controls/               negative controls on tandem and feedback models
│   ├── controls_ml_priority/   priority control on the merge line
│   ├── runtime/                execution times of the 108 benchmark models (30 runs each)
│   ├── runtime_extended/       execution times of the 15 extended models (30 runs each)
│   └── c4_rule_profile.json    rule applications and time per rule group, tandem n = 1, 5, 20
│
├── notebooks/                  Jupyter notebooks (seed 42, horizon 500)
│
└── scripts/
    ├── run_msre.py             runs the benchmark configurations
    ├── compare_results.py      compares two result folders seed by seed
    ├── extract_results.py      prints summary tables from results/
    ├── negative_controls.py    builds, predicts, runs, and reports the negative controls
    ├── priority_control.py     the same for the merge-line priority control
    ├── priority_extra.py       three further variants of the merge-line control
    ├── extended_benchmarks.py  runs the extended benchmarks
    ├── ml_make_jsons.py        writes the merge-line specifications
    ├── ml_make_configs.py      writes the merge-line configurations
    ├── c4_trace_excerpt_n2.py  traces one job through the three translations
    ├── c4_rule_profile.py      counts rule applications per formalism
    ├── c5_macro_step_histogram.py  counts macro-steps by length in the three translations
    ├── fig_controls.py         draws the negative-control figure
    ├── collect_runtime.py      collects execution times of the benchmark models
    ├── collect_runtime_extended.py collects execution times of the extended models
    ├── summarize_runtime.py    prints timing summaries
    ├── c5_plot_profiles.py     draws the profile figure
    ├── c5_timing_dispersion.py prints the dispersion statistics of the timings
    ├── c6_distinguishing_props.py  counts the distinguishing propositions
    ├── validate_json_inputs.py checks that input/ regenerates models/
    └── generate_notebooks.py   regenerates the notebooks from configs/
```

The warehouse model is a further worked example. It does not appear in the paper.

## Installation

```bash
python -m venv venv
source venv/bin/activate        # on Windows use venv\Scripts\activate
pip install -r requirements.txt
```

This installs `simasm==0.9.1`, the release the paper describes. The scripts use the installed package. Jupyter is needed only for the notebooks.

## Quick start

Print the summary tables of the shipped results.

```bash
python scripts/extract_results.py
```

Run the tandem models in all three pairs with the quick settings of the configurations.

```bash
python scripts/run_msre.py --topology tandem --out results_quick
```

Or open a notebook and run all cells. Each `%%simasm verify` cell tests one topology, size, and formalism pair.

```bash
jupyter notebook notebooks/tandem_msre.ipynb
```

## Reproducing the results of the paper

All commands run from the repository root.

### Benchmark results

The configurations default to seed 42 and a horizon of 100 so that they run quickly. The paper uses seeds 42 to 71 and a horizon of 500, which the runner takes as options.

```bash
python scripts/run_msre.py --run-length 500 --seeds 42-71 --timeout 0 --out results_check
python scripts/compare_results.py results results_check
```

The first command writes fresh results to `results_check` and leaves `results/` untouched. If it is interrupted, the same command resumes where it stopped. `--pair` and `--topology` restrict the run. The second command compares the two folders seed by seed on the verdict, the number of alignment states checked, and the number of main-rule applications of each model. It exits with an error if any seed differs. These quantities are deterministic for a given seed, so they reproduce exactly on any machine.

The full run covers 108 configurations and 3,240 seeds. It takes several hours, most of it in the largest models.

### Negative controls

```bash
python scripts/negative_controls.py predict --out results_check/controls
python scripts/negative_controls.py run --out results_check/controls
python scripts/negative_controls.py report --out results_check/controls

python scripts/priority_control.py predict --out results_check/controls_ml_priority
python scripts/priority_control.py run --out results_check/controls_ml_priority
python scripts/priority_control.py report --out results_check/controls_ml_priority

python scripts/priority_extra.py run --out results_check/controls_ml_priority
python scripts/priority_extra.py report --out results_check/controls_ml_priority
```

Each control perturbs one translation and tests it against an unperturbed one. For each control and seed, `predict` computes the expected outcome independently of the tester, either the index of the first failing alignment state or no failure at all. The report lists how many seeds were rejected, the reason, the index of the first failure, and whether the observed outcome equals the predicted one. The seeds take the form of a range such as `--seeds 42-71`, which is the default.

### Extended benchmarks

```bash
python scripts/extended_benchmarks.py --out results_check/extended
```

The figure of the negative controls (seed 42) is drawn from the shipped control results by

```bash
python scripts/fig_controls.py --out results_check
```

### Trace, macro-step mix, and rule profile

```bash
python scripts/c4_trace_excerpt_n2.py
python scripts/c5_macro_step_histogram.py
python scripts/c4_rule_profile.py --sizes 1,5,20 --seed 42 --T 500 --out results_check/c4_rule_profile.json
```

The first follows one job through the EG, DEVS, and ACD models of the two-station tandem (seed 42). It cuts each run at its alignment states, checks that the three translations agree in time and labels at all of them, and prints every main-rule application of the job grouped by macro-step, with the alignment states that close them. `--raw` prints the state after each application instead. The second prints how many macro-steps take one, two, three, and four main-rule applications in the EG, DEVS, and ACD models of the tandem and feedback topologies with n = 1, 5, and 20 (seed 42, horizon 500). It counts the applications between consecutive alignment states. The applications at time 0, before the first alignment state, are not counted, and each run ends with a macro-step of one application, the one that passes the horizon, so K equals the count of the MSRE tester and is the same in the three translations. The third counts rule applications and measures the time spent in each group of rules. The counts reproduce exactly. The times depend on the machine.

### Execution times

```bash
python scripts/collect_runtime.py --reps 30 --warmup 2 --out-dir results/runtime_local
python scripts/summarize_runtime.py --compare results/runtime_local

python scripts/collect_runtime_extended.py --reps 30 --warmup 2 --out-dir results/runtime_extended_local
```

Execution times are the mean wall-clock seconds of one simulation run over 30 seeds at a horizon of 500, after two warm-up runs. Every model runs alone on the SimASM stepper. The shipped times in `results/runtime/` and `results/runtime_extended/` were collected in one sitting on 22 December 2026, one model after another on an otherwise idle laptop with an Intel Core i9-13900HX, under Python 3.12.4 and SimASM 0.9.1. The benchmark models took 267 minutes and the extended models 7.5 minutes. The rule profile in `results/c4_rule_profile.json` comes from the same sitting.

Both collection scripts check every run's number of main-rule applications against the shipped files, seed by seed. These counts must match exactly. Absolute times depend on the machine and will not reproduce. The ordering of the formalisms and the approximate ratios should.

The following commands summarize the shipped times.

```bash
python scripts/summarize_runtime.py
python scripts/c5_timing_dispersion.py
python scripts/c5_plot_profiles.py --out results_check
```

The first prints the times next to the step counts of the paper. The second prints the coefficient of variation of each model over its 30 runs and checks, for each configuration, whether every EG run is faster than every ACD run and every ACD run faster than every DEVS run. This holds in 32 of the 36 configurations. In the four others the runs of two formalisms overlap. The coefficient of variation is 3.7% to 9.2% in 107 of the 108 models. In the EG model of the feedback network with n = 10, a group of runs took about twice as long as the others, which gives 32%. The runs are kept as measured. The third command draws the profile figure.

### Distinguishing propositions

```bash
python scripts/c6_distinguishing_props.py --seeds 42-71 --out results_check/c6_distinguishing_props.json
```

This counts, for each of the 36 configurations, how many of the 20n atomic propositions hold at some alignment states and fail at others over the 30 runs (Section V-B of the paper, 3,297 of 5,100 in total). It runs the EG model of each configuration. The shipped result is `results/c6_distinguishing_props_30seeds.json`.

## Reading the results

**Index convention.** The result files number alignment states from 1 in the field `boundary_k`. The paper numbers them from 0. A failure at `boundary_k` in a result file is therefore a failure at index `boundary_k - 1` in the paper. The control results store both, as `boundary_k` and `paper_k`.

**Horizon.** The configurations in `configs/` use a horizon of 100. The results in `results/` use 500. Pass `--run-length 500` to match them.

**Observation level.** The labels are propositions on the state of each station. They give the exact queue length up to 10 (`queue_i_eq_0` to `queue_i_eq_10`, and `queue_i_ge_11` beyond), the exact number of busy servers (`busy_i_eq_0` to `busy_i_eq_5`), and the two propositions `QueueNonEmpty` and `ServerBusy`. This is 20 propositions per station.

## Benchmark topologies

| Topology | Description | Sizes |
|----------|-------------|-------|
| Tandem | $n$ stations in series | $n \in \{1,2,3,4,5,7,10,15,20\}$ |
| Feedback | $n$ stations with recirculation to station 1 | $n \in \{1,2,3,4,5,7,10,15,20\}$ |
| Fork-join | $n$ parallel branches between a fork and a join | $n \in \{1,2,3,4,5,7,10,15,20\}$ |
| Hybrid | $m$ tandem stations and $b$ fork-join branches | $(m,b) \in \{2,3,4\} \times \{2,3,4\}$ |

All benchmark models use a service capacity of 5, a mean inter-arrival time of 1.25, and a mean service time of 1.0.

## Formalisms

| Formalism | Execution algorithm | Reference |
|-----------|---------------------|-----------|
| Event Graph (EG) | Next-event time advance | Schruben (1983) |
| Activity Cycle Diagram (ACD) | Activity scanning | Tocher (1963) |
| DEVS | Abstract simulator | Zeigler et al. (2000) |

## Model specifications

Every SimASM model in `models/` is generated from a JSON specification in `input/` by the converter of its formalism. The following command regenerates the 108 benchmark models and checks that each equals the committed file.

```bash
python scripts/validate_json_inputs.py
```

## Requirements

- Python 3.10 or later
- `simasm == 0.9.1`
- Jupyter, for the notebooks only
