"""Обратный индекс по токеновым тройкам с добавлением новых версий сдач."""

from collections.abc import Iterable

from .features import Features, Gram
from .search import FullScan


class TokenIndex(FullScan):
    algorithm = "rare-grams-1"

    def __init__(self, probes: int = 3) -> None:
        super().__init__()
        if probes < 1:
            raise ValueError("Нужна хотя бы одна тройка для поиска")
        self._probes = probes
        self._postings: dict[tuple[str, Gram], set[str]] = {}
        # Не накапливаем множества соседей всех сдач.
        self._last: tuple[tuple[str, str, str], frozenset[str]] | None = None

    @property
    def version(self) -> str:
        return f"{self.algorithm}/{self._probes}/{self._digest.hexdigest()}"

    def add(self, item: Features) -> None:
        known = item.submission_id in self.items
        super().add(item)
        if known:
            return
        for gram in item.grams:
            self._postings.setdefault((item.assignment_id, gram), set()).add(item.submission_id)
        self._last = None

    def candidates(self, query: Features) -> Iterable[str]:
        key = (query.submission_hash, query.config_hash, self.version)
        if self._last is not None and self._last[0] == key:
            return self._last[1]

        def frequency(gram: Gram) -> tuple[int, Gram]:
            return len(self._postings[query.assignment_id, gram]), gram

        rarest = sorted(query.grams, key=frequency)[: self._probes]
        selected = set[str]()
        for gram in rarest:
            selected.update(self._postings[query.assignment_id, gram])
        result = frozenset(selected)
        self._last = key, result
        return result
