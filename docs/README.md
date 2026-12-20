# Maintained documentation

Start with the [README](../README.md), [working instructions](../AGENTS.md)
and [operator runbook](../HIBERNATION.md). The [experiment plan](EXPERIMENTS.md)
separates the December 1 benchmark, the dev-only 1.1.0 comparison and
the three papers.

## Operations and reproducibility

- [Storage](STORAGE-GUIDE.md) covers CHPC scratch, archives and cache policy.
- [Testing](TESTING.md) covers offline checks, the [two-member Slurm job](slurm/clyfar_test.sbatch) and retained-cycle comparisons.
- [Environment setup](setup_conda.md) describes Miniforge and Conda.
- [Replay profiles](replay_resource_profiles.md) list Slurm resource choices.

## Methods and interfaces

- [Scenario Q&A](SCENARIOS.md) covers the forecast tree and alternatives.

- [Release methods](RELEASES.md) cover operational changes, fallbacks and the paper control.
- [Project overview](project_overview.md) covers architecture, ownership and provenance.
- [External data](external_data_references.md) and [Herbie queries](herbie_api_cheatsheet.md) describe GEFS inputs.
- [Verification](../verif/README.md) identifies the scorecard and forecast data contract.

Update this index with the maintained references. Keep generated outputs,
dated reports and research plans in their owning repositories.
