"""One module per sensor board. Each wraps that board's driver behind a `Route` and reports failures as SensorError.

Every module imports its driver only when you build its sensor class, so a missing driver costs nothing until then.
"""
