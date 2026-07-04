# Support Matrix

This file records the current support status after the core/plugin refactor. Claims are intentionally tied to tests or direct LLDB validation.

## Status Legend

- Supported: behavior is covered by tests or verified manually.
- Partial: behavior exists but is not yet validated broadly enough.
- Planned: targeted by the roadmap but not validated yet.

## Current Baseline

| Area                                | Status    | Notes                                                                                                                                                                                                       |
| :---------------------------------- | :-------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Pure Python unit tests              | Supported | Traversal logic, extraction, pointer resolution, schema adapters, plugin APIs, renderer payloads, webview sessions, and ABI-specific `std::vector` layouts run locally.                                      |
| Real LLDB session validation        | Partial   | The integration harness and fixtures exist, but this environment reports missing/unavailable `debugserver`; skipped launch tests are treated as environment limitations, not formatter failures.             |
| CodeLLDB webview display path       | Partial   | Stateful panel creation, disposal recovery, async in-place `post_message` refresh, and renderer payload updates are covered with tests; live CodeLLDB validation remains manual.                             |
| Terminal browser fallback           | Partial   | Implementation exists and command error paths are covered, but automated browser launch validation is intentionally out of scope for unit tests.                                                             |
| Custom node-based containers        | Supported | Standard and alternate schema families are covered by adapter-based extraction, formatter tests, and plugin API tests.                                                                                      |
| Smart pointers                      | Supported | Shared pointer resolution covers raw pointers and common `unique_ptr` / `shared_ptr` wrapper shapes with mock and real-fixture validation.                                                                  |
| libc++ internal layouts             | Supported | Real LLDB fixture coverage validates libc++-style smart pointers, `std::optional`, `std::string`, `std::pair`, and `std::vector`.                                                                           |
| libstdc++ internal layouts          | Supported | Mock ABI coverage validates libstdc++-style `shared_ptr` and `std::vector` storage layouts; the integration harness can probe libstdc++ build variants when available locally.                              |
| SVG/D3 renderer pipeline            | Supported | List, sequence, tree, and graph HTML templates use bundled local SVG/D3/ELK assets with schema-backed renderer payload tests, JavaScript smoke tests, adaptive label handling, and shared PNG export paths. |
| Large-structure performance         | Partial   | Formatter adapter, storage-probe, and webview template caches are covered by focused tests; CI baselines and real-LLDB performance gates are still pending.                                                 |
| Extraction observability            | Supported | `formatter_explain`, schema diagnostics, and opt-in summary diagnostics expose matched fields, plugin provenance, and warnings for supported structures.                                                     |
| Multi-toolchain integration probing | Partial   | The integration harness can discover and try compiler / stdlib variants, but actual availability depends on the local machine and installed toolchains.                                                     |

## Immediate Follow-Up

- Run live LLDB integration tests in an environment with `debugserver` available and record the exact LLDB, Python, compiler, and standard-library versions.
- Run one live CodeLLDB visual QA pass in a trusted IDE session and capture screenshots for list, sequence, tree, and graph webviews.
- Grow STL coverage beyond the currently validated `vector`, `string`, `optional`, and `pair` cases when new formatters are added.
- Promote focused performance tests into one canonical CI environment before making performance claims for a public release.
