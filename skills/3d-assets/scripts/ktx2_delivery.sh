#!/usr/bin/env bash
# KTX2 DELIVERY
# Turn an engine GLB (PNG or JPEG textures) into a web or engine GLB with KTX2 (Basis Universal) textures
# and meshopt geometry, then validate it.
#
#   ktx2_delivery.sh IN.glb OUT.glb [--size 2048] [--data-size 1024] [--small GLOB --small-size 256] [--engine] [-- optimize flags]
#   ktx2_delivery.sh exports/Lantern.glb exports/Lantern.web.glb --size 1024 --small '*glass*' --small-size 256
#   ktx2_delivery.sh exports/Crate.glb exports/Crate.engine.glb --engine   (Godot: no meshopt)
#   ktx2_delivery.sh exports/Crate.glb exports/Crate.ktx2.glb --size 1024
#   ktx2_delivery.sh exports/Well.glb exports/Well.ktx2.glb -- --prune false --resample false
#
# Slot choice, measured on wood_crate (2026-12-12) with normal_error.py:
#   normalTexture         UASTC level 3, no RDO. Crate at level 2: mean 0.7, p99 5.4 degrees, 808 KB at 1K
#                         (ETC1S: mean 8.1, p99 67. WebP lossy: mean 4.9, p99 37. Both fail.)
#                         Rocky stone_fire_pit at level 2: p99 8.07 (fails 8.0); level 3: 7.80 for 0.3 % more
#                         bytes; level 4: 7.66 for 3.8 % more. Even a 2K level-2 encode gave p99 8.11.
#   occlusion, metallicRoughness (ORM)  UASTC: ETC1S shares endpoints across channels, so AO, roughness
#                         and metallic would bleed into each other
#   baseColor, emissive   ETC1S (sRGB), about 7x smaller than UASTC
# gltf-transform never applies UASTC RDO to a slot matching *normal*, whatever --rdo says, so the normal
# map is always plain UASTC. RDO through `ktx create` directly saved only 17 percent at lambda 0.25 and
# failed p99 from lambda 0.5 up, so this script does not bypass it.
#
# --size caps colour textures (default 2048), --data-size caps normal and ORM (default: same as --size).
# --small GLOB encodes the textures whose name or URI matches GLOB first, capped at --small-size (default
# 256), with the same per-slot codecs. The later passes skip them because gltf-transform never re-encodes
# a KTX2 texture. Use it for a minor material with its own full texture set (lantern glass: 48 triangles).
# Order matters: textures are encoded on the raw GLB first and meshopt runs last. optimize always gets
# --flatten false --join false --simplify false --palette false --texture-compress false. Anything after
# `--` goes to optimize as well (--prune false for sockets and pivots, --resample false for spins).
# --engine skips optimize entirely: Godot 4.7.2 refuses EXT_meshopt_compression, and engines do their own
# vertex compression on import.
# Needs KTX-Software 4.4+ (`ktx` on PATH) and gltf-transform. Set GLTF_TRANSFORM to override the
# command (default: `pnpm exec gltf-transform`). Exit 1 when any texture is left un-encoded.
set -euo pipefail

usage() { sed -n '2,10p' "$0" >&2; exit 2; }
[ "$#" -ge 2 ] || usage
in="$1"; out="$2"; shift 2
size=2048; data_size=""; small=""; small_size=256; engine=0; extra=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --size) size="$2"; shift 2 ;;
    --data-size) data_size="$2"; shift 2 ;;
    --engine) engine=1; shift ;;
    --small) small="$2"; shift 2 ;;
    --small-size) small_size="$2"; shift 2 ;;
    --) shift; extra=("$@"); break ;;
    *) echo "ktx2_delivery: unknown option $1" >&2; usage ;;
  esac
done
data_size="${data_size:-$size}"
[ -f "$in" ] || { echo "ktx2_delivery: input not found: $in" >&2; exit 2; }
command -v ktx >/dev/null || { echo "ktx2_delivery: ktx (KTX-Software 4.4+) not on PATH" >&2; exit 2; }
read -r -a gt <<< "${GLTF_TRANSFORM:-pnpm exec gltf-transform}"

tmp="$(mktemp -d)"
trap 'rm -f "$tmp"/s1.glb "$tmp"/s2.glb "$tmp"/s3.glb "$tmp"/n.glb "$tmp"/a.glb "$tmp"/b.glb; rmdir "$tmp"' EXIT

src="$in"
if [ -n "$small" ]; then
  echo "--- small pass: textures matching $small (max $small_size px) ---"
  "${gt[@]}" uastc "$in" "$tmp/s1.glb" --pattern "$small" --slots "normalTexture" --level 3 --zstd 18 --resize "$small_size"
  "${gt[@]}" uastc "$tmp/s1.glb" "$tmp/s2.glb" --pattern "$small" --slots "{occlusionTexture,metallicRoughnessTexture}" --level 2 --zstd 18 --resize "$small_size"
  "${gt[@]}" etc1s "$tmp/s2.glb" "$tmp/s3.glb" --pattern "$small" --slots "{baseColorTexture,emissiveTexture}" --resize "$small_size"
  src="$tmp/s3.glb"
fi
echo "--- uastc level 3: normal (max $data_size px) ---"
"${gt[@]}" uastc "$src" "$tmp/n.glb" --slots "normalTexture" --level 3 --zstd 18 --resize "$data_size"
echo "--- uastc level 2: occlusion, metallicRoughness (max $data_size px) ---"
"${gt[@]}" uastc "$tmp/n.glb" "$tmp/a.glb" --slots "{occlusionTexture,metallicRoughnessTexture}" \
  --level 2 --zstd 18 --resize "$data_size"
echo "--- etc1s: baseColor, emissive (max $size px) ---"
"${gt[@]}" etc1s "$tmp/a.glb" "$tmp/b.glb" --slots "{baseColorTexture,emissiveTexture}" --resize "$size"
if [ "$engine" = 1 ]; then
  echo "--- engine file: no meshopt ---"
  cp "$tmp/b.glb" "$out"
else
  echo "--- optimize: meshopt only ---"
  "${gt[@]}" optimize "$tmp/b.glb" "$out" --compress meshopt --texture-compress false \
    --flatten false --join false --simplify false --palette false ${extra[@]+"${extra[@]}"}
fi

echo "--- validate ---"
"${gt[@]}" validate "$out"

report="$("${gt[@]}" inspect "$out" --format csv 2>/dev/null || true)"
left="$(printf '%s\n' "$report" | grep -ciE 'image/(png|jpeg|webp)' || true)"
size_in=$(wc -c < "$in" | tr -d ' ')
size_out=$(wc -c < "$out" | tr -d ' ')
echo "KTX2_DELIVERY input_bytes=$size_in output_bytes=$size_out unencoded_textures=$left output=$out"
if [ "$left" != "0" ]; then
  echo "ktx2_delivery: $left texture(s) still PNG, JPEG or WebP (a slot outside the lists above). Inspect $out." >&2
  exit 1
fi
