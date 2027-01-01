#!/bin/sh
# Every check, on this computer: ./check.sh
set -eu
cd "$(dirname "$0")"
cargo fmt --check
cargo clippy --all-targets --quiet -- -D warnings
cargo test --quiet
cargo audit --quiet --deny warnings
# Only what git would publish: build output is full of random-looking text.
git ls-files -co --exclude-standard | tr '\n' '\0' | xargs -0 -n 1 gitleaks dir --no-banner --redact --log-level warn
echo "All checks passed."
