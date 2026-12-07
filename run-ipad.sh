#!/bin/sh
# iPad access uses the same password-protected HTTPS gateway as other LAN devices.
exec "$(dirname "$0")/run-lan.sh" "$@"
