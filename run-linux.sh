#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export DOTNET_ROOT="/home/lastmeee/.dotnet"
export PATH="$DOTNET_ROOT:$PATH"

BIN="$DIR/Eclipse.Linux/bin/Release/net9.0/Eclipse"
if [ ! -x "$BIN" ]; then
    dotnet build "$DIR/Eclipse.Linux/Eclipse.Linux.csproj" -c Release
fi

exec "$BIN" "$@"
