import pytest

from benchmarks.servers import local_stack


@pytest.fixture(scope="module")
def stack():
    with local_stack() as running:
        yield running
