#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
image_dir="$script_dir/resized_600x400"
remote=${1:-${HOKKUSAI_HOST:-cruz@einky.local}}
case "$remote" in
    -*|*:*|*/*) echo "Expected an SSH host or alias" >&2; exit 2 ;;
esac

if [ ! -d "$image_dir" ]; then
    echo "Image directory not found: $image_dir" >&2
    exit 1
fi

set -- "$image_dir"/*.jpg
if [ ! -f "$1" ]; then
    echo "No JPEG images found in $image_dir" >&2
    exit 1
fi

ssh -o StrictHostKeyChecking=yes "$remote" 'mkdir -p ~/hokkusai'
scp -o StrictHostKeyChecking=yes "$@" "$remote:hokkusai/"
