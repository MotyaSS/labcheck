from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest

from labcheck.sources import JSONLSource


@pytest.mark.parametrize("how", ["normal", "break", "exception"])
def test_stream_lifetime(how):
    stream = BytesIO(b"{}\n{}\n")
    path = Path("example.jsonl")

    def read():
        with JSONLSource(path).open() as records:
            for _ in records:
                assert not stream.closed
                if how == "break":
                    break
                if how == "exception":
                    raise RuntimeError("consumer stopped")

    with patch.object(Path, "open", return_value=stream):
        if how == "exception":
            with pytest.raises(RuntimeError, match="consumer stopped"):
                read()
        else:
            read()
    assert stream.closed
