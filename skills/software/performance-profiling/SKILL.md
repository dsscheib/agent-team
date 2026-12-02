---
name: performance-profiling
description: >-
  Measure-first methodology for diagnosing latency, CPU, memory, I/O, query plans,
  locks, and caching bottlenecks. Use when profiling slow paths, reviewing hotspots,
  or validating performance changes.
---

# Performance & Profiling

## Steps
1. State the target workload, data size, hardware assumptions, and bottleneck hypothesis before changing code.
2. Capture a repeatable baseline benchmark or profile (latency percentiles, throughput, allocations, query plan, or lock contention).
3. Target the dominant measured bottleneck (algorithmic complexity, N+1 queries, allocations, I/O round-trips, or lock scope) rather than micro-optimizing cold code.
4. Preserve correctness, error handling, and readability when applying optimizations.

## Verification
- Re-run the exact same benchmark or profiler after changes and report baseline vs. post-change metrics alongside any unmeasured production-scale caveats.
