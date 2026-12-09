# ADR: WinUI 3 Frontend and Python Backend Boundary

## Decision

Use a dedicated Python process with a versioned localhost IPC service for the incremental migration. WinUI owns presentation and user interaction; Python remains authoritative for parsing, alignment, Vosk, device profiles, FFmpeg orchestration, subtitles, and persisted settings.

## Alternatives

| Option | Benefits | Costs | Decision |
|---|---|---|---|
| Embedded CPython | Low message latency | Difficult deployment, GIL/thread ownership, crash coupling | Rejected |
| Local JSON/HTTP process | Crash isolation, incremental migration, easy diagnostics | JSON is unsuitable for video frames | Chosen for control/state |
| Named pipes | Efficient local transport and explicit security | More native plumbing and tooling | Future replacement if HTTP becomes limiting |
| Full C++ rewrite | Native performance | Rewrites stable Python/Vosk/FFmpeg behavior | Rejected for migration |

## Protocol rules

- Bind only to `127.0.0.1`.
- Keep `/health`, `/state`, and `/command` backward compatible within protocol version 1.
- Add request IDs, structured errors, and event streaming before exposing long-running operations.
- Never transfer camera frames through JSON; use shared memory or a D3D11 shared texture for the preview milestone.
- Bridge-only startup must not show Qt dialogs.
- Backend shutdown must stop monitoring, recognition, recording, and the IPC listener.

## Consequences

The legacy PySide6 frontend remains a rollback/reference implementation. WinUI can be tested independently, but feature parity is only complete when each matrix row has acceptance evidence.
