# Working on miseblood

Native Blood CLI for Linux. Preserve installed Rust mise, shell startup files and unrelated work. Confirm scope/revision; use relevant README, [agent map](docs/agent-map.json) and [context](docs/context.md). Use direct tools when sufficient. Select applicable [skills](docs/skills.md) automatically, respecting disablement/explicit selection.

- Use Blood skill for `.blood`, manifests and compiler diagnostics, or `blood guide`, `blood guide packages`, `blood guide std`. Check `blood pkg search` / `blood map --sig` before reusable helpers. Run `blood test` during edits and `blood check`, `blood lint`, `blood build` before delivery; pin audited inputs and commit the lock.
- Use the [isolated mise wrapper](docs/environments.md). Run affected checks, `ci` for setup/validation, `security` for workflow/security. Follow [executor-owned validation](docs/environments.md#executor-owned-validation); Muse covers execution or coverage gaps.
- Benchmark with disposable roots, explicit task trust, offline mode and synthetic data. Verify outputs/exit codes before timing. No machine maintenance benchmarks or credential/environment dumps.
- Follow [Git workflow](docs/git-workflow.md) and [issues](docs/issues.md): one writer per branch; commit useful changes early, then meaningful increments; verify remote recovery before long checks/handoffs. Use tracked Markdown offline. Public repo: scan outgoing changes for secrets; only publish reviewed work within scope; private checkpoints belong in approved private storage, not public branches.
- Open focused PRs; apply [risk-based merge policy](docs/git-workflow.md#risk-based-merge-policy), verifying exact head/base, checks, reviews and protections. Eligible routine auto-merge only after gates pass. High-risk changes still need independent review and specific user approval. KETA is an optional reviewer. Preserve rollback; clean up only after confirmed delivery.

Update docs, tasks and tests together; report exact revisions, measured differences, limitations and blockers.
