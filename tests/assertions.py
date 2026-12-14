"""Assertions that the test modules share."""


def expect_error(error_type, operation) -> Exception:
    """Call `operation()`, check that it raises `error_type`, and return the error so the test can inspect it."""
    try:
        operation()
    except error_type as error:
        return error
    raise AssertionError(f"expected {error_type.__name__}")
