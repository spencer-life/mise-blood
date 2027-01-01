# Working on mise-blood

This is a native Blood CLI for Linux. Preserve the installed Rust mise, shell
startup files, and unrelated work. Read the relevant README sections and confirm
branch, revision and scope. Consult the [agent map](docs/agent-map.json) for
matching routes and the [context guide](docs/context.md) when resuming work.
Use direct tools when sufficient. Follow [executor-owned validation](docs/environments.md#executor-owned-validation).
Muse covers execution or coverage gaps when available.

- Use the Blood skill for `.blood` files, manifests and compiler diagnostics.
  If unavailable, run `blood guide`, `blood guide packages` and `blood guide std`.
  Check `blood pkg search` and `blood map --sig` before writing reusable helpers.
  Run `blood test` during edits and `blood check`, `blood lint`, and `blood build`
  before delivery. Pin audited inputs and commit the package lock.
- Use [skill guidance](docs/skills.md) for the other applicable tools, respecting
  explicit selection and disablement. Use the isolated wrapper described in
  [environments](docs/environments.md) for mise tasks. Run affected checks,
  including `ci` for setup and validation changes, and `security` for workflow
  or security changes. Keep security checks and report missing coverage.
- Use disposable fixture roots, explicit task trust, offline mode and synthetic
  data for comparisons. Verify outputs and exit codes before timing. Avoid
  logging credentials, environment dumps or real secret references. Never run
  machine maintenance tasks as benchmarks.
- Keep [issues](docs/issues.md) and the [Git workflow](docs/git-workflow.md)
  current. Keep one writer per branch. Review and commit coherent changes, push
  reviewed changes to an authorized task branch and verify the remote SHA.
  This repository is public. Review outgoing commits for sensitive material,
  run the secret scan and follow [public delivery](docs/git-workflow.md).
  Reserve the private checkpoint helper for private repositories. Keep
  unpublished work in [approved private storage](docs/git-workflow.md#verified-recovery-checkpoints).
  Save before long checks and handoffs. Use tracked work items offline.
- Open a focused PR against the intended base. Verify current-head checks,
  reviews, protection, and scope under the [risk-based merge policy](docs/git-workflow.md#risk-based-merge-policy).
  Use auto-merge only for eligible routine changes after their gates pass.
  High-risk changes still need independent review and specific user approval.
  KETA is an optional reviewer. Preserve
  rollback paths and clean up only after confirmed delivery.

Adapt documentation, tasks and tests together as the supported behavior changes.
Record exact revisions, measured differences, remaining limitations and blockers.
