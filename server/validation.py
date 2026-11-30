"""Validation shared by REST job creation and TCP uploads."""

from pathlib import PurePosixPath


OPERATIONS = {
    "text_report": {"extension": ".txt"},
    "csv_summary": {"extension": ".csv"},
}


def validate_filename(filename, operation):
    if not isinstance(filename, str):
        return "INVALID_FILENAME"
    try:
        encoded_length = len(filename.encode("utf-8"))
    except UnicodeEncodeError:
        return "INVALID_FILENAME"
    if not 1 <= encoded_length <= 255 or filename in {".", ".."} or "\x00" in filename:
        return "INVALID_FILENAME"
    if "/" in filename or "\\" in filename or PurePosixPath(filename).name != filename:
        return "INVALID_FILENAME"
    expected_extension = OPERATIONS.get(operation, {}).get("extension")
    if expected_extension is None:
        return "INVALID_OPERATION"
    if not filename.lower().endswith(expected_extension):
        return "INVALID_EXTENSION"
    return None
