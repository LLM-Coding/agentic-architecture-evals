"""Errors that more than one module raises."""


class ToolMissingError(Exception):
    """A program this step needs is not installed, so the step cannot happen at all."""
