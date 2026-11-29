#!/usr/bin/env bash
# Install the relaxed faillock policy (see system/faillock/faillock.conf) and
# clear any current lockout for the invoking user.
#
# Run: sudo ~/dotfiles/system/apply-faillock.sh
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run with sudo." >&2
    exit 1
fi

here=$(dirname "$(readlink -f "$0")")
[[ -f /etc/security/faillock.conf.orig ]] || cp -a /etc/security/faillock.conf /etc/security/faillock.conf.orig
install -m644 "$here/faillock/faillock.conf" /etc/security/faillock.conf

if [[ -n "${SUDO_USER:-}" ]]; then
    faillock --user "$SUDO_USER" --reset
fi

echo "Done. Active settings:"
grep -vE '^\s*(#|$)' /etc/security/faillock.conf
