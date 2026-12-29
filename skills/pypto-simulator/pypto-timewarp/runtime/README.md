# v10 Runtime Patch Set

These patches capture the source changes required by `per_edge_boundary_insertion`. They are source inputs, not prebuilt binaries and not a compatibility promise for other revisions.

## Base Revisions

- Parent PyPTO checkout: `98752784548b777b2377a9084411c3716eb341d6`
- Nested runtime checkout: `c1f89ea431f5306f78c0e4ab9573c829756d7f1e`

## Patch Digests

- `pypto-runtime-v10.patch`: `c7b3d42ca113d52e91d1b02511ff4ca30e6817497783e2a6fb91eb08b0ada116`
- `pypto-python-v10.patch`: `33953760fa750ebf27a05888cb17f5c257ef2da96261f3e6124095c48c1a0d7c`

Verify before applying:

```bash
sha256sum pypto-runtime-v10.patch pypto-python-v10.patch
test "$(git -C /path/to/pypto rev-parse HEAD)" = 98752784548b777b2377a9084411c3716eb341d6
test "$(git -C /path/to/pypto/runtime rev-parse HEAD)" = c1f89ea431f5306f78c0e4ab9573c829756d7f1e
git -C /path/to/pypto apply --check /path/to/pypto-python-v10.patch
git -C /path/to/pypto/runtime apply --check /path/to/pypto-runtime-v10.patch
```

Apply in a disposable branch/worktree, never over an accepted runtime workspace:

```bash
git -C /path/to/pypto apply /path/to/pypto-python-v10.patch
git -C /path/to/pypto/runtime apply /path/to/pypto-runtime-v10.patch
```

## Required Validation

Build an isolated runtime output and run at least:

```text
test_run_terminal_record
test_a2a3_tmr_scheduler_retirement
test_a2a3_tmr_causal_virtual_release_order
test_a2a3_tmr_task_state
```

Then run the skill's sleep metadata and timewarp tests. The resulting libraries must expose:

```text
metadata magic 0x5059545E
terminal magic 0x5059544F43545738
clock mode PER_EDGE_BOUNDARY_INSERTION (7)
```

Hash AICPU, host and AICore libraries and bind those hashes into runtime identity. Source identity must hash the nested runtime HEAD, tracked diff and allowed untracked test content; a dirty parent gitlink is insufficient.

If either base revision differs, do not force-apply. Port the changes, resolve ABI/layout differences explicitly, rerun all tests, and publish a new patch set with new base revisions and digests.
