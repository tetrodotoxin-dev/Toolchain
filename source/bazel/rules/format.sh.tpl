#!/bin/sh
set -eu
directory=${0%/*}
exec __FORMATTER__ --style "$directory/__STYLE__" --compile-commands "$directory/__COMMANDS__" "$@"
