"""Open every public route and its context help in both isolated libraries."""

from tests.support.desktop_kit import offline_libraries, run
from tests.support.page_tour import TOUR

run(
    "tour41",
    TOUR,
    prepare=offline_libraries,
    timeout=170000,
)
