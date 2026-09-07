"""The system stays usable at a realistic test-suite size.

docs/13_TESTING_AND_ACCEPTANCE.md sections 66-68 ask for large reports, large
histories and measured rather than assumed performance. The measurement that
actually protects a product is not a stopwatch - a fast machine hides an N+1
and a slow one fails a threshold for no reason. It is:

    does the cost of a request grow with the size of the database?

A list endpoint that issues one query per row looks fine on the twelve rows a
developer has locally and falls over on a real suite. So these tests compare
query COUNTS between a small dataset and a large one, and assert response
sizes stay bounded. Both are machine-independent and both fail loudly for the
right reason.

A wall-clock assertion is included for ingestion only, and deliberately
generous: it exists to catch an accidental quadratic, not to police a target
the documentation does not set.

Reference: docs/13_TESTING_AND_ACCEPTANCE.md sections 66, 67, 68
           docs/10_API_SPECIFICATION.md section 48
"""

from __future__ import annotations

import time
from xml.sax.saxutils import escape

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

API = "/api/v1"


def build_report(*, tests: int, failures: int, suite_name: str) -> bytes:
    """A JUnit report of a realistic size, with real distinct error text."""
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<testsuites>",
        f'<testsuite name="{escape(suite_name)}" tests="{tests}" '
        f'failures="{failures}" errors="0" skipped="0" time="120.0" '
        'timestamp="2026-08-20T09:15:00+00:00">',
    ]
    for index in range(tests):
        name = f"scale_test_{index:04d}"
        classname = f"com.example.scale.Suite{index % 20}"
        if index < failures:
            message = f"Expected 200 but got 5{index % 10}0 for /api/item/{index}"
            parts.append(
                f'<testcase name="{name}" classname="{classname}" time="1.0">'
                f'<failure message="{escape(message)}" '
                f'type="java.lang.AssertionError">{escape(message)}\n'
                f"\tat com.example.scale.Suite{index % 20}.run(Suite.java:{index})"
                "</failure>"
                f"<system-out>request {index}</system-out>"
                "</testcase>"
            )
        else:
            parts.append(
                f'<testcase name="{name}" classname="{classname}" time="0.5"/>'
            )
    parts.append("</testsuite></testsuites>")
    return "".join(parts).encode("utf-8")


def ingest(client: TestClient, content: bytes, name: str):
    return client.post(
        f"{API}/test-runs/ingest",
        files={"file": (name, content, "application/octet-stream")},
    )


class QueryCounter:
    """Counts SQL statements issued while the block runs."""

    def __init__(self, session: Session) -> None:
        self._connection = session.connection()
        self.statements: list[str] = []

    def _record(self, conn, cursor, statement, *args):  # noqa: ANN001
        self.statements.append(statement)

    def __enter__(self):
        event.listen(self._connection.engine, "before_cursor_execute", self._record)
        return self

    def __exit__(self, *exc):
        event.remove(self._connection.engine, "before_cursor_execute", self._record)
        return False

    def __len__(self) -> int:
        return len(self.statements)


@pytest.mark.db
class TestLargeReportIngestion:
    def test_a_thousand_test_report_ingests_correctly(
        self, client: TestClient
    ):
        """Correct counts first. Speed matters only if the numbers are right."""
        report = build_report(tests=1000, failures=200, suite_name="Scale Suite")

        started = time.perf_counter()
        response = ingest(client, report, "scale_1000.xml")
        elapsed = time.perf_counter() - started

        assert response.status_code == 201, response.text[:400]
        data = response.json()["data"]
        assert data["parsed_records"] == 1000
        assert data["failed_to_parse_records"] == 0
        assert data["failures_ready_for_analysis"] == 200

        run = client.get(f"{API}/test-runs/{data['run_id']}").json()["data"]
        assert run["total_tests"] == 1000
        assert run["failed_tests"] == 200

        # Generous on purpose: this catches an accidental quadratic, not a
        # missed performance target. The documentation sets no number.
        assert elapsed < 120, f"1000-test ingestion took {elapsed:.1f}s"

    def test_the_stored_failures_match_the_report(self, client: TestClient):
        report = build_report(tests=300, failures=120, suite_name="Count Suite")
        run_id = ingest(client, report, "scale_300.xml").json()["data"]["run_id"]

        listing = client.get(
            f"{API}/failures", params={"test_run_id": run_id, "page_size": 1}
        ).json()

        assert listing["pagination"]["total"] == 120

    def test_a_large_report_is_not_returned_in_one_page(self, client: TestClient):
        """The documented page cap holds however large the run is."""
        report = build_report(tests=250, failures=200, suite_name="Page Suite")
        run_id = ingest(client, report, "scale_400.xml").json()["data"]["run_id"]

        body = client.get(
            f"{API}/failures", params={"test_run_id": run_id, "page_size": 1000}
        )

        # Asking for more than the maximum is refused rather than served.
        assert body.status_code == 422


@pytest.mark.db
class TestQueryCostDoesNotGrowWithData:
    """The N+1 guards. Each compares a small dataset against a large one."""

    def _two_datasets(self, client: TestClient) -> tuple[str, str]:
        small = ingest(
            client,
            build_report(tests=10, failures=5, suite_name="Small Suite"),
            "small.xml",
        ).json()["data"]["run_id"]
        large = ingest(
            client,
            build_report(tests=250, failures=150, suite_name="Large Suite"),
            "large.xml",
        ).json()["data"]["run_id"]
        return small, large

    def test_the_failure_list_costs_the_same_at_any_size(
        self, client: TestClient, session: Session
    ):
        small, large = self._two_datasets(client)

        def cost(run_id: str) -> int:
            with QueryCounter(session) as counter:
                client.get(
                    f"{API}/failures",
                    params={"test_run_id": run_id, "page_size": 50},
                )
            return len(counter)

        assert cost(small) == cost(large)

    def test_the_run_list_costs_the_same_at_any_size(
        self, client: TestClient, session: Session
    ):
        self._two_datasets(client)

        with QueryCounter(session) as first:
            client.get(f"{API}/test-runs", params={"page_size": 1})
        with QueryCounter(session) as second:
            client.get(f"{API}/test-runs", params={"page_size": 50})

        assert len(first) == len(second)

    def test_the_dashboard_costs_the_same_at_any_size(
        self, client: TestClient, session: Session
    ):
        """An aggregate must be an aggregate, not a loop over rows."""
        with QueryCounter(session) as empty:
            client.get(f"{API}/dashboard")

        self._two_datasets(client)

        with QueryCounter(session) as loaded:
            client.get(f"{API}/dashboard")

        assert len(loaded) == len(empty)

    def test_the_executions_list_costs_the_same_at_any_size(
        self, client: TestClient, session: Session
    ):
        small, large = self._two_datasets(client)

        def cost(run_id: str) -> int:
            with QueryCounter(session) as counter:
                client.get(
                    f"{API}/test-runs/{run_id}/executions", params={"page_size": 50}
                )
            return len(counter)

        assert cost(small) == cost(large)

    def test_the_filtered_list_costs_the_same_as_the_unfiltered_one(
        self, client: TestClient, session: Session
    ):
        """The Phase 13 filters use subqueries, not per-row lookups."""
        self._two_datasets(client)

        with QueryCounter(session) as plain:
            client.get(f"{API}/failures", params={"page_size": 50})
        with QueryCounter(session) as filtered:
            client.get(
                f"{API}/failures",
                params={
                    "page_size": 50,
                    "review_status": "NOT_REVIEWED",
                    "jira_status": "NOT_DRAFTED",
                    "analysis_status": "NOT_ANALYZED",
                },
            )

        assert len(filtered) == len(plain)


@pytest.mark.db
class TestResponsesStayBounded:
    def test_a_large_run_does_not_produce_an_unbounded_response(
        self, client: TestClient
    ):
        report = build_report(tests=300, failures=250, suite_name="Bounded Suite")
        run_id = ingest(client, report, "bounded.xml").json()["data"]["run_id"]

        body = client.get(
            f"{API}/failures", params={"test_run_id": run_id, "page_size": 100}
        )

        assert len(body.json()["data"]) == 100
        # A page of the largest permitted size stays a sane payload.
        assert len(body.content) < 2_000_000, len(body.content)

    def test_search_over_a_large_dataset_stays_paged(self, client: TestClient):
        ingest(
            client,
            build_report(tests=250, failures=200, suite_name="Search Suite"),
            "searchable.xml",
        )

        body = client.get(f"{API}/search", params={"q": "Expected 200"}).json()

        # Every documented group is capped rather than returned whole.
        for key, value in body["data"].items():
            if isinstance(value, list):
                assert len(value) <= 100, f"{key} returned {len(value)} rows"
