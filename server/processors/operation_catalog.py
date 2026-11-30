"""The only processing operations available to the worker."""

from server.processors.csv_summary import process_csv_summary
from server.processors.text_report import process_text_report


PROCESSORS = {
    "text_report": process_text_report,
    "csv_summary": process_csv_summary,
}


def list_operations():
    return [
        {"name": "text_report", "extension": ".txt"},
        {"name": "csv_summary", "extension": ".csv"},
    ]
