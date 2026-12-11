
import json
import logging

from fastapi.testclient import TestClient

from app.core.logging_config import JsonFormatter
from app.main import app


def test_json_formatter_includes_readiness_failure_context():
    record = logging.LogRecord(
        name="routeforge",
        level=logging.ERROR,
        pathname=__file__,
        lineno=10,
        msg="Readiness dependency unavailable",
        args=(),
        exc_info=None,
    )

    record.event = "readiness_dependency_failed"
    record.dependency = "road_graph"
    record.error_type = "RuntimeError"
    record.request_id = "request-test-001"

    formatted = JsonFormatter().format(record)
    log_entry = json.loads(formatted)

    assert log_entry["level"] == "ERROR"
    assert log_entry["message"] == "Readiness dependency unavailable"
    assert log_entry["event"] == "readiness_dependency_failed"
    assert log_entry["dependency"] == "road_graph"
    assert log_entry["error_type"] == "RuntimeError"
    assert log_entry["request_id"] == "request-test-001"
    assert log_entry["timestamp"]
    assert log_entry["logger"] == "routeforge"


def test_unexpected_exception_returns_safe_response_and_is_logged(
    caplog,
):
    test_path = "/__test__/unhandled-exception"

    original_debug = app.debug
    original_middleware_stack = app.middleware_stack

    def trigger_unexpected_exception():
        raise RuntimeError("Sensitive internal test failure")

    routeforge_logger = logging.getLogger("routeforge")
    routeforge_logger.addHandler(caplog.handler)

    try:
        app.debug = False
        app.middleware_stack = None

        app.add_api_route(
            test_path,
            trigger_unexpected_exception,
            methods=["GET"],
        )

        with TestClient(
            app,
            raise_server_exceptions=False,
        ) as test_client:
            response = test_client.get(test_path)

        assert response.status_code == 500

        response_data = response.json()

        assert response_data["detail"] == "Internal server error."
        assert response_data["request_id"]
        assert response.headers["X-Request-ID"] == (
            response_data["request_id"]
        )

        assert "Sensitive internal test failure" not in response.text

        exception_records = [
            record
            for record in caplog.records
            if record.name == "routeforge"
            and record.getMessage() == "Unhandled application exception"
        ]

        assert exception_records

        log_record = exception_records[-1]

        assert log_record.event == "unhandled_exception"
        assert log_record.request_id == response_data["request_id"]
        assert log_record.status_code == 500
        assert log_record.exc_info is not None

    finally:
        routeforge_logger.removeHandler(caplog.handler)

        app.router.routes = [
            route
            for route in app.router.routes
            if getattr(route, "path", None) != test_path
        ]

        app.middleware_stack = original_middleware_stack
        app.debug = original_debug
