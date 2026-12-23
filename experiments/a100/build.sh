#!/usr/bin/env bash
# Run on a Linux build host with a CUDA 12.6 toolkit, CMake and GCC 11.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
base=$(cd -- "$here/../.." && pwd)
patch="$base/patches/llama.cpp-7b923e60-l1.patch"
commit=5c9cd370bbf6c9fa4aaf4a73fd28c89df47d6098
test "$(sha256sum "$patch" | cut -d' ' -f1)" = 13fe40d7ac79205fd969285360d4c857ff07bd974f17c4af7c5c91a052bbb584
checkout=$(cd -- "${1:?supply llama.cpp checkout with 5c9cd370}" && pwd)
mkdir -- "${2:?supply a fresh output directory}"
out=$(cd -- "$2" && pwd)
for name in lab general; do
    stage="$out/$name"
    mkdir -p "$stage/src"
    git -C "$checkout" archive "$commit" | tar -x -C "$stage/src"
    (cd "$stage/src" && git apply "$patch")
    cp "$here"/{overlay.py,ds_lab.hpp,general.py,smoke.cpp} "$stage/"
    if [[ $name = general ]]; then python3 "$stage/general.py"; fi
    python3 "$stage/overlay.py" "$stage/src"
    "${CXX:-g++}" -std=c++17 -I"$stage/src/common" "$stage/smoke.cpp" -o "$stage/smoke"
    "$stage/smoke"
    cmake -S "$stage/src" -B "$stage/build" -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_CUDA_ARCHITECTURES=80-real -DGGML_CUDA=ON -DGGML_NATIVE=OFF \
        -DGGML_OPENMP=OFF -DBUILD_SHARED_LIBS=OFF -DLLAMA_BUILD_SERVER=ON \
        -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG" -DCMAKE_C_FLAGS_RELEASE="-O2 -DNDEBUG"
    cmake --build "$stage/build" --target llama-server --parallel "${JOBS:-6}"
    gzip -nc -3 "$stage/build/bin/llama-server" > "$out/$name.gz"
    sha256sum "$stage/build/bin/llama-server" "$out/$name.gz"
done
