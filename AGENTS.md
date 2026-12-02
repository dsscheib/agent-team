# Agent Team Bootstrap maintenance

- Keep the installer standard-library-only, project-local and dry-run by default. Use disposable projects for apply and runtime tests. Do not change global client settings or downstream projects while testing this generator.
- Keep role defaults and escalation in `catalog/roles.json`, responsibilities in `catalog/role_details.json`, and reusable domain workflows in `skills/`. Update generated guidance and README together.
- Use `python3 -m unittest discover -s tests -v` and `python3 bootstrap.py --list`. The CI matrix covers Python 3.11–3.13. Run authenticated checks separately using `docs/runtime-smoke.md`; never equate rendered fields or model self-report with effective runtime settings.
- Preserve existing custom content. Add a regression for changes to write containment, content ownership, or hardware gates.
- Ask questions directly in chat. Do not use interactive question widgets.
