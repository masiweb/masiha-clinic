#!/usr/bin/env bash
set -Eeuo pipefail
# Deliberately fail closed until the existing-installation migration is validated.
printf '%s\n' 'Core-only migration from integrated installations is not yet validated. No changes were made.' >&2
exit 1
