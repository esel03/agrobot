#!/bin/bash
set -euo pipefail
umask 077
cd /srv/agrobot
bin/uv venv --python 3.11.17 infra/tools
bin/uv pip install --python infra/tools/bin/python cmake
url=$(python3 -I -B -c "import json,urllib.request;print(next(x['url'] for x in json.load(urllib.request.urlopen('https://pypi.org/pypi/llama-cpp-python/0.3.37/json'))['urls'] if x['digests']['sha256']=='bf4108fc76e933ea4969b61b1e281a2d232dd3e43361d1fdca5e2e029d62f729'))")
curl --proto '=https' -fsSL --retry 3 "$url" -o infra/llama-src.tar.gz
echo 'bf4108fc76e933ea4969b61b1e281a2d232dd3e43361d1fdca5e2e029d62f729  infra/llama-src.tar.gz'|sha256sum -c -
mkdir -p infra/llama-src
tar xzf infra/llama-src.tar.gz --strip-components=1 -C infra/llama-src llama_cpp_python-0.3.37/vendor/llama.cpp
infra/tools/bin/cmake -S infra/llama-src/vendor/llama.cpp -B infra/build -DGGML_NATIVE=OFF -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_AVX512=OFF -DGGML_CUDA=OFF -DGGML_FMA=ON -DGGML_F16C=ON -DBUILD_SHARED_LIBS=ON -DGGML_CCACHE=OFF -DCMAKE_BUILD_TYPE=Release -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_CURL=OFF
infra/tools/bin/cmake --build infra/build --target ggml-cpu -j 10
mkdir -p lib/avx2
cp -a infra/build/bin/libggml-cpu.so* lib/avx2/
sha256sum lib/avx2/libggml-cpu.so.1.0.0 >infra/avx2.sha256
