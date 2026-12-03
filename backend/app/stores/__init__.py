"""Store registry. DELETION_ORDER puts derived copies before the source record."""

from .cache import RecallCacheStore
from .records import RecordStore
from .summaries import SummaryStore
from .vectors import VectorStore


def build_stores() -> dict[str, object]:
    stores = [RecallCacheStore(), SummaryStore(), VectorStore(), RecordStore()]
    return {store.name: store for store in stores}


DELETION_ORDER = [
    RecallCacheStore.name,
    SummaryStore.name,
    VectorStore.name,
    RecordStore.name,
]
