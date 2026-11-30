"""CSV column summaries with strict header and row validation."""

import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def process_csv_summary(input_path):
    with input_path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        try:
            raw_headers = next(reader)
        except StopIteration as exc:
            raise ValueError("CSV must contain a header row") from exc

        headers = [header.strip() for header in raw_headers]
        if not headers or any(not header for header in headers):
            raise ValueError("CSV headers must not be empty")
        if len(set(headers)) != len(headers):
            raise ValueError("CSV headers must be unique after trimming")

        columns = {header: [] for header in headers}
        data_row_count = 0
        for row in reader:
            if row == []:  # A truly blank record; a comma-only row is not blank.
                continue
            if len(row) != len(headers):
                raise ValueError("CSV row has a different number of fields than the header")
            data_row_count += 1
            for header, value in zip(headers, row):
                cleaned = value.strip()
                if cleaned:
                    columns[header].append(cleaned)

    summaries = {}
    for header, values in columns.items():
        if not values:
            summaries[header] = {"non_empty_count": 0}
            continue

        numbers = []
        all_numeric = True
        for value in values:
            try:
                number = Decimal(value)
            except InvalidOperation:
                all_numeric = False
                break
            if not number.is_finite():
                all_numeric = False
                break
            numbers.append(number)

        if all_numeric:
            mean = (sum(numbers) / len(numbers)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            summaries[header] = {
                "value_count": len(numbers),
                "min": float(min(numbers)),
                "max": float(max(numbers)),
                "mean": float(mean),
            }
        else:
            summaries[header] = {"non_empty_count": len(values)}

    return {"data_row_count": data_row_count, "columns": summaries}
