"""Text file statistics."""


def process_text_report(input_path):
    with input_path.open("r", encoding="utf-8", newline="") as source:
        text = source.read()
    return {
        "character_count": len(text),
        "word_count": len(text.split()),
        "line_count": len(text.splitlines()),
    }
