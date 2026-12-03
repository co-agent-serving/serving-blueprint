---
name: install-pypto-stack
description: Activate the task-selected environment and verify pinned PyPTO compiler and runtime components before model or serving validation.
---

# Install the Selected PyPTO Stack

Use the task's selected PyPTO source, package metadata and environment contract
as the version authority. Resolve their roots and activation mechanism from task
inputs; this skill does not assume a checkout layout or a particular launcher.
Do not take pins from an unrelated local installation. If the required
activation mechanism is missing or ineffective, report the concrete gap rather
than creating or replacing an environment. Install only in the selected
environment, outside the system interpreter and any restricted delivery package.

## Verify environment and source identity

Confirm the PyPTO source revision or package digest matches the task manifest;
when a source distribution contains a separate runtime component, verify that
component against its declared revision as well. Record complete revisions.
Activate the selected environment through its declared mechanism and verify
that the interpreter and package installer resolve inside it. Do not mistake a
previously activated shell environment for an effect of the activation step.
Use that interpreter's `python -m pip` throughout.

Read the complete PTO-ISA revision, PTOAS version and applicable package
digests from the task's version manifest or the verified PyPTO source as
specified by the task. Missing or malformed pins,
unsupported Python/architecture wheels or unmet source requirements are gaps to
resolve; do not substitute the newest release.

## Install the selected versions

1. From the verified PyPTO root, install `python -m pip install -e ".[dev]"`.
   If stale build state requires a clean rebuild, move the confirmed local build
   directory aside first; preserve user changes and unrelated worktrees.
2. Obtain the task-selected PTO-ISA source outside the delivery package, check
   out or unpack the declared revision and verify its identity. Reuse only a
   matching clean source; use an independent directory instead of overwriting
   mismatched local work. From the PyPTO runtime source selected by the task,
   install:

   ```bash
   PTO_ISA_ROOT=<verified-pto-isa-root> python -m pip install -v .
   ```

   This installs the selected Simpler runtime. Handle stale local runtime build
   directories with the same preservation rule.
3. Use the pinned `PTOAS_VERSION` to find the matching release on
   [PTOAS Releases](https://github.com/hw-native-sys/PTOAS/releases), or use the
   package source explicitly specified by the task. Choose the wheel whose
   Python, ABI and Linux platform tags appear in the activated interpreter's
   `python -m pip debug --verbose` output. Use the task's SHA-256 pin if provided,
   otherwise use the digest published for that exact release asset. Set
   `PTOAS_WHEEL_URL` to the asset's download URL, `PTOAS_WHEEL_PATH` to a path
   outside the delivery package with the original wheel filename, and
   `PTOAS_WHEEL_SHA256` to the expected digest.

   ```bash
   mkdir -p "$(dirname -- "$PTOAS_WHEEL_PATH")" &&
     curl --fail --location --output "$PTOAS_WHEEL_PATH" "$PTOAS_WHEEL_URL" &&
     printf '%s  %s\n' "$PTOAS_WHEEL_SHA256" "$PTOAS_WHEEL_PATH" | sha256sum --check &&
     python -m pip install "$PTOAS_WHEEL_PATH"
   ```

   Record the release tag, wheel URL and filename, expected SHA-256, digest
   source and verification result in external task evidence. Keep the wheel
   and pip cache outside the delivery package.

Do not let pip choose a different compiler/runtime version implicitly.

## Verify the installed stack

In the same environment, import `pypto` and `simpler` and inspect their actual
import origins. PyPTO must come from the selected source or package, Simpler
from its pinned runtime source, and PTO-ISA from the recorded revision. Use
`command -v ptoas`, `ptoas --version` and `python -m pip show ptoas` to confirm
that the CLI and installed distribution resolve in the activated environment
and match the pinned version.

Save environment identity, Python version, component versions/origins, PyPTO and
ISA revisions, wheel name/digest, commands and exit codes in external task
evidence.
An installation or identity failure does not authorize model implementation,
NPU verification or final delivery acceptance under this workflow. The final
package records the verified PyPTO identity wherever the task requires it;
wheels, toolchain sources and installation caches stay external.
