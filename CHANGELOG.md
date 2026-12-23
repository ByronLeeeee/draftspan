# Changelog

[简体中文](CHANGELOG_ZH.md) · [Overview](README.md)

## Unreleased

- Added the opt-in [regular edit policy](include/regular_edits.hpp), synthetic workload generator and [two RTX 6000D comparisons](RESULTS.md#regular-edits-v5).
- Added the [six-way DraftSpan Edit experiment](experiments/a100/RESULTS.md), A100 records and English Colab examples.
- Added a llama.cpp v1.2.0 patch alongside the legacy benchmark patch. CI checks both pins and upstream master.
- Added CI for Linux and Windows, Python and C++ tests, patch header verification and package builds.
- Handled filtered and reasoning-only streams and repeated finish reasons on usage frames. Excluded unanswered and filtered streams from probe rankings.
- Validated credentials before dispatch, standardized UTF-8 CLI output and serialized first-delta callbacks.
- Matched Python lookup buckets to C++, added optional index preparation and guarded zero draft limits in the llama.cpp patch.
- Made English the default for the guides and added `_ZH` counterparts.

## [0.1.1](https://github.com/ByronLeeeee/draftspan/releases/tag/v0.1.1)

Added the MIT license to the project and Python package. Published RTX 6000D prototype results, methodology and aggregate measurements.

## [0.1.0](https://github.com/ByronLeeeee/draftspan/releases/tag/v0.1.0)

First release with request-local lookup, shared prefix scheduling, Python adapters, a C++17 header, a llama.cpp patch and portable benchmarks.
