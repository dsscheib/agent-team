# Security Policy

## Scope and trust boundaries

- **Project-local writes only.** `bootstrap.py` previews by default. It validates selected paths, rejects symlinks and nonregular targets, and rechecks paths before writing. It never changes global CLI configuration.
- **No multi-file transaction.** Edits use guarded atomic replacement. Stop other edits to managed files during installation. Earlier writes are not rolled back if a later write fails.
- **Permissions belong to the client.** Role scope and tool settings are not substitutes for a filesystem sandbox. For strict Codex reviews, use a separate read-only session with no external write-capable tools. Run inspectors in a disposable checkout or give them an explicitly writable report location.
- **API credentials in `tools/kicad/check_availability.py`:** Credentials (`DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET`, `MOUSER_API_KEY`, and optional `FEEDER_URL`/`FEEDER_API_KEY`) are read from environment variables or `*.env` files in `$DISTRIBUTOR_API_DIR` (default `~/.config/distributor-api`). The script warns if `*.env` files have group/other permissions, never writes secrets into reports or error output, and requires `https://` for non-localhost `FEEDER_URL` endpoints.
- **Hardware safety:** No tool or kit sends G-code, starts prints, flashes firmware, energizes hardware, or submits fabrication/part orders.

## Reporting a vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities.

Instead, report issues privately using GitHub's **Private Vulnerability Reporting** in this repository's **Security** tab ("Report a vulnerability"), and include:

- The affected file or command
- Reproduction steps or proof of concept
- Potential impact and any suggested mitigation
