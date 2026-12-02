---
name: devops-ci
description: >-
  Runbook for reproducible builds, CI/CD workflows, health checks, rollback paths,
  observability, and backup verification. Use when editing CI pipelines, containers,
  packaging, or deployment configuration.
---

# DevOps & CI/CD

## Steps
1. Discover the target runtime, container tooling, CI system, and existing release scripts before making changes.
2. Keep builds reproducible (pinned tool/base versions, explicit build inputs, no hidden workspace state).
3. Ensure CI changes validate real tests/linters and avoid leaking secrets in logs, artifacts, or image layers.
4. Verify health checks, rollback steps, structured logging/metrics, and backup/restore assumptions for deployment changes.
5. Never deploy or modify live infrastructure, registries, or production secrets without explicit human approval.

## Verification
- Run local build, container smoke, or workflow-validation checks and report exact commands passed vs. what still depends on remote CI runners.
