"""Bound native CPU pools before importing embedding/index libraries.

https://docs.pytorch.org/docs/2.15/generated/torch.set_num_threads.html
https://github.com/facebookresearch/faiss/wiki/Threads-and-asynchronous-calls
No duplicate-runtime suppression or unsafe OpenMP flags are enabled.
"""

import os


def native_thread_limit():
    value = os.getenv("INTERNIQ_NUMERICAL_THREADS", "1")
    if not value.isdigit() or not 1 <= int(value) <= 4:
        raise ValueError("INTERNIQ_NUMERICAL_THREADS must be between 1 and 4")
    return int(value)


def configure_native_environment():
    limit = str(native_thread_limit())
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ.setdefault(name, limit)
