# Project Agent Guide

## Ouroboros / OpenCode

This project uses OpenCode as the Ouroboros runtime backend.

Use specification-first workflow commands when shaping or executing work:

| Command | Purpose |
| --- | --- |
| `ooo interview` | Clarify vague requirements before implementation |
| `ooo seed` | Convert interview results into a Seed specification |
| `ooo run` | Execute a Seed through the Ouroboros workflow engine |
| `ooo evaluate` | Run verification/evaluation on an artifact |
| `ooo status` | Check execution status and drift |
| `ooo unstuck` | Generate alternative approaches when blocked |
| `ooo setup` | Refresh runtime and MCP integration |

OpenCode-specific notes:

- Ouroboros is configured for `runtime_backend: opencode`.
- The intended OpenCode integration mode is `plugin`.
- Keep command routing through the installed Ouroboros/OpenCode bridge rather than adding project-local command shims.
- Prefer Seed specs for non-trivial features before implementation.
