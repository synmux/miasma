"""Assertions that the test modules share."""


def expect_error(error_type, operation) -> Exception:
    """Call `operation()`, check that it raises `error_type`, and return the error so the test can inspect it."""
    try:
        operation()
    except error_type as error:
        return error
    raise AssertionError(f"expected {error_type.__name__}")


def close_to(actual: float, expected: float, relative_tolerance: float = 1e-6) -> bool:
    """Return whether `actual` is within `relative_tolerance` of `expected`, for results of float arithmetic."""
    return abs(actual - expected) <= relative_tolerance * abs(expected)
