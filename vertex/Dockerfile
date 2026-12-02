# Contender 3 (the cross-encoder) as a Vertex AI custom training job on one GPU.
# Same code and the same pinned uv lock as lid; the one difference is torch's
# build: the same version, from PyTorch's CUDA index instead of its CPU index
# (CUDA 12.x builds first, for older GPU drivers; for torch 2.15.0 only the
# CUDA 13 index has it, so the image carries CUDA 13.2 and needs a driver for it).
# The CUDA build's own nvidia-* and triton wheels come with it and are not in
# uv.lock; the build log records their versions.
# The model revision is baked in, so the job needs no network at run time.
#
#   docker build -f vertex/Dockerfile --build-arg MODEL_REVISION=<sha> .
# Entry point: python -m cull (e.g. crossenc-run --work /gcs/<bucket>/work).
FROM python:3.11-slim
ARG MODEL_REVISION
ARG UV_VERSION=0.8.9
WORKDIR /app
RUN pip install --no-cache-dir "uv==${UV_VERSION}"
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --extra dense
RUN TV=$(.venv/bin/python -c "import torch; print(torch.__version__.split('+')[0])") && \
    for cu in cu126 cu128 cu130; do \
      uv pip install --python .venv/bin/python --reinstall-package torch "torch==${TV}" \
        --index-url "https://download.pytorch.org/whl/${cu}" --extra-index-url https://pypi.org/simple && break; \
    done && .venv/bin/python -c "import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda)"
ENV HF_HOME=/opt/hf
RUN test -n "${MODEL_REVISION}" && .venv/bin/python -c "import sys; from huggingface_hub import snapshot_download; print(snapshot_download('cross-encoder/ms-marco-MiniLM-L-6-v2', revision=sys.argv[1]))" "${MODEL_REVISION}"
# Vertex mounts the host's NVIDIA driver at /usr/local/nvidia; a plain Python
# base image does not put it on the library path, and torch then finds no driver.
ENV LD_LIBRARY_PATH=/usr/local/nvidia/lib64:/usr/local/nvidia/lib PATH=/usr/local/nvidia/bin:$PATH
# transformers 5 swaps in Hub-downloaded kernels on CUDA; off, so the GPU runs
# the stock PyTorch layers, as lid's CPU runs do (and the image stays offline).
ENV USE_HUB_KERNELS=NO HF_HUB_OFFLINE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["/app/.venv/bin/python", "-m", "cull"]
