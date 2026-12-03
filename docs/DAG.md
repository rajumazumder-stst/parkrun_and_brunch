# DAGs

Three views of the refresh as directed acyclic graphs: what starts it, the
order the pipeline's steps run in, and how data travels from parkrun to each
app tab. Drawn from `scripts/parkrun_refresh.sh`, `parkrun_pipeline.py`
(`refresh`, `_finalize`, `ensure_views`) and the SQL each tab runs, as of
3 Dec 2026 (`d6c5232`).

**These are hand-kept.** Nothing generates them or tests them against the
code. When a step is added to `_finalize()`, a table to `ensure_schema()`, or a
tab starts reading a new table, update the matching diagram in the same change.

GitHub renders the Mermaid blocks; in VS Code, a Mermaid preview extension does.

## 1. What starts a refresh

Every trigger ends in one script, and the push is the deploy. The freshness
stamp is written only after the push succeeds, so a failed push still counts
as a missed weekend and the login prompt asks again.

```mermaid
flowchart TD
    sat["launchd · Sat 14:30"] --> auto
    sun["launchd · Sun 11:00"] --> auto
    login["login prompt<br/>missed weekend"] --> auto
    manual["manual run"] -->|runs directly| lock
    auto["parkrun_autorefresh.sh<br/>scheduling policy"] -->|calls| lock

    subgraph refresh_sh ["scripts/parkrun_refresh.sh"]
        lock["take lock<br/>already running? exit 0"]
        pull["pull clone, self-deploy scripts<br/>a failed pull only warns"]
        seed["seed local DB if missing<br/>pipeline seed, from the snapshot"]
        pipe["pipeline refresh<br/>diagram 2, on parkrun_local.duckdb"]
        push["commit + push audit files<br/>results CSV, labels CSV, snapshot"]
        stamp["write freshness stamp"]
        sync["sync ~/Documents working copy<br/>never fails"]
        ok["notify: refreshed + the model's calls"]
        lock --> pull --> seed --> pipe --> push --> stamp --> sync --> ok
    end

    push -->|git push| cloud["Streamlit Cloud<br/>redeploys"]
    seed -. fails .-> fail["notify failure, exit 1"]
    pipe -. fails .-> fail
    push -. fails .-> fail

    classDef deploy stroke:#e4002b,stroke-width:3px
    classDef failure stroke:#e4002b,stroke-dasharray:4 3
    class push deploy
    class fail failure
```

## 2. Pipeline steps

Inside `python parkrun_pipeline.py refresh`. Path A and Path B are the only
fork: a failed events download or corruption gate never blocks the results
scrape. After them, the ten steps of `_finalize()` run in one fixed order
because later steps read what earlier ones wrote.

Dashed boxes can fail without stopping the refresh; every other error stops it
(and `parkrun_refresh.sh` then notifies and pushes nothing). Dotted edges are
the two orderings the `_finalize()` docstring calls out.

```mermaid
flowchart TD
    start["parkrun_pipeline.py refresh<br/>target: PARKRUN_PIPELINE_DB"] --> q{"schema present?"}
    q -->|yes| A["reconcile_events<br/>Path A · events.json<br/>gate fails: warn, keep data"]
    q -->|yes| B["upsert_results<br/>Path B · all 3 athletes or none"]
    q -->|no| boot["bootstrap<br/>seed CSVs, full scrape"]
    A --> f1
    B --> f1
    boot --> f1

    subgraph finalize ["_finalize() — order matters"]
        f1["apply_travel_times<br/>→ travel_times"]
        f2["apply_course_difficulty<br/>→ course_difficulty"]
        f3["apply_event_countries<br/>→ event_countries"]
        f4["apply_rule_labels<br/>→ run_modes (rule)"]
        f5["apply_model_labels<br/>→ run_modes (model)"]
        f6["build_model_estimates<br/>→ model_estimates (write-once)"]
        f7["update_current_targets<br/>→ current_targets (frozen)"]
        f8["export_results_snapshot<br/>→ data/parkrun_results.csv"]
        f9["export_run_modes<br/>→ data/parkrun_run_modes.csv"]
        f10["build_snapshot<br/>→ data/parkrun_snapshot.duckdb"]
        f1 --> f2 --> f3 --> f4 --> f5 --> f6 --> f7 --> f8 --> f9 --> f10
    end

    f2 -. feature .-> f5
    f5 -. sets mode .-> f7

    classDef nonfatal stroke-dasharray:5 4
    class A,f1,f5 nonfatal
```

Non-fatal steps: `reconcile_events` (corruption gate, or a rolled-back
reconcile, only logs), `apply_travel_times` (no homes file, no ORS key,
`PARKRUN_TRAVEL=off` or an ORS error), `apply_model_labels`
(`PARKRUN_ESTIMATOR=off`, or scipy missing).

An empty schema turns `refresh` into `bootstrap`, which overwrites the
committed CSVs — always name the target (`CLAUDE.md`, `docs/DEV.md` § Open
decisions).

## 3. Data lineage

Source → table → view → app tab. Every head-to-head result passes through the
buggy label: `run_modes` enters `v_results_moded`, which feeds both
`v_head_to_head` and `v_saturday_targets`, so relabelling one run can change a
placing back to 2023.

```mermaid
flowchart LR
    subgraph sources ["Sources"]
        web["parkrun.org.uk<br/>/all/ pages"]
        sheet["review sheet<br/>labels by hand"]
        est["buggy_estimator.py<br/>model calls"]
        ors["OpenRouteService"]
        ej["events.json"]
        csv["data/*.csv seeds"]
    end

    subgraph tables ["Tables (written by the refresh)"]
        results
        run_modes
        model_estimates
        buggy_handicap
        current_targets
        travel_times
        event_countries
        country_lookup
        events
        course_difficulty
        athletes
    end

    subgraph views ["Views (recomputed on read)"]
        v_overlap
        v_results_moded
        v_head_to_head
        v_saturday_targets
    end

    subgraph tabs ["App tabs"]
        t1["1 · Who runs when"]
        t2["2 · Head-to-head summary"]
        t3["3 · Head-to-head detail"]
        t4["4 · Form by Saturday"]
        t5["5 · Where they meet"]
        t6["6 · What the model guessed"]
    end

    web --> results
    sheet --> run_modes
    est --> run_modes
    est --> model_estimates
    ors --> travel_times
    ej --> events
    csv --> events
    csv --> event_countries
    csv --> country_lookup
    csv --> course_difficulty
    csv --> athletes

    results --> v_overlap
    results --> v_results_moded
    results --> v_head_to_head
    results --> v_saturday_targets
    run_modes --> v_results_moded
    buggy_handicap --> v_head_to_head
    v_results_moded --> v_head_to_head
    v_results_moded --> v_saturday_targets

    v_overlap --> t1
    v_results_moded --> t1
    v_results_moded --> t2
    current_targets --> t2
    v_head_to_head --> t2
    v_head_to_head --> t3
    v_saturday_targets --> t4
    v_head_to_head --> t5
    travel_times --> t5
    event_countries --> t5
    country_lookup --> t5
    run_modes --> t6
    model_estimates --> t6
```

Left out to keep the paths readable: `events` and `athletes` are joined almost
everywhere for names and coordinates, and `results` is also read directly by
tabs 5 and 6. `current_targets` is computed by the refresh from the same
91-day window, and `course_difficulty` is an estimator feature (diagram 2);
`buggy_handicap` is set by hand.

Every table above ships in `data/parkrun_snapshot.duckdb`, which the hosted
app serves. `travel_times` has no origin column.
