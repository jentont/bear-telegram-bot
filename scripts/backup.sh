#!/bin/sh
set -eu
umask 077
dest=${1:?Specify a new dump file}
test ! -e "$dest"
tmp=$(mktemp "${dest}.XXXXXX")
trap 'rm -f "$tmp"' EXIT
docker compose exec -T db pg_dump -U orbit -d orbit -Fc > "$tmp"
docker compose exec -T db pg_restore -l < "$tmp" >/dev/null
mv "$tmp" "$dest"
