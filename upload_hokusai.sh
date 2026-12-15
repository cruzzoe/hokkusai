#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
image_dir="$script_dir/resized_600x400"
remote='cruz@192.168.50.89'

if [ ! -d "$image_dir" ]; then
    echo "Image directory not found: $image_dir" >&2
    exit 1
fi

set -- "$image_dir"/*.jpg
if [ ! -f "$1" ]; then
    echo "No JPEG images found in $image_dir" >&2
    exit 1
fi

ssh "$remote" 'mkdir -p ~/hokkusai'
scp "$@" "$remote:hokkusai/"
