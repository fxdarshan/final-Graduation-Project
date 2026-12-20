"""Phase 0: memory used by one way of running the embedding model. Temporary.

python scripts/measure-model.py full|small [noarena]
"""

import sys
import time

from fastembed import TextEmbedding

NAMES = {"full": "nomic-ai/nomic-embed-text-v1.5", "small": "nomic-ai/nomic-embed-text-v1.5-Q"}
QUESTION = "search_query: Why was I charged when I sold shares?"


def status(field: str) -> int:
    with open("/proc/self/status") as lines:
        return next(int(x.split()[1]) // 1024 for x in lines if x.startswith(field))


options = {"enable_cpu_mem_arena": False} if "noarena" in sys.argv else {}
name = NAMES[sys.argv[1]]
if "download" in sys.argv:
    TextEmbedding(name, cache_dir=".cache/models")
    sys.exit()
model = TextEmbedding(name, cache_dir=".cache/models", local_files_only=True, **options)
for _ in range(3):
    list(model.embed([QUESTION]))
start = time.perf_counter()
for _ in range(20):
    list(model.embed([QUESTION]))
ms = (time.perf_counter() - start) * 50
print(
    f"RESULT {' '.join(sys.argv[1:]):15} now {status('VmRSS')} MB, "
    f"peak {status('VmHWM')} MB, {ms:.0f} ms a question"
)
