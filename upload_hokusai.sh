#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
image_dir="$script_dir/gpt_images"
remote=${1:-${HOKKUSAI_HOST:-cruz@einky.local}}
case "$remote" in
    -*|*:*|*/*) echo "Expected an SSH host or alias" >&2; exit 2 ;;
esac

if [ ! -d "$image_dir" ]; then
    echo "Image directory not found: $image_dir" >&2
    exit 1
fi

set -- "$image_dir"/*.png
if [ ! -f "$1" ]; then
    echo "No PNG images found in $image_dir" >&2
    exit 1
fi

output=$(mktemp -d)
trap 'rm -f "$output"/*.jpg; rmdir "$output"' EXIT
for image do
    name=$(basename "$image" .png)
    magick "$image" -auto-orient -background white -alpha remove -alpha off \
        -colorspace sRGB -filter Lanczos -resize '800x480' -gravity center \
        -extent 800x480 -strip -sampling-factor 4:4:4 -quality 93 "$output/$name.jpg"
done
set -- "$output"/*.jpg
ssh -o StrictHostKeyChecking=yes "$remote" 'mkdir -p ~/hokkusai'
scp -o StrictHostKeyChecking=yes "$@" "$remote:hokkusai/"
