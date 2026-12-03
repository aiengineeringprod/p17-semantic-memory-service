def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def parse_vector(text: str) -> list[float]:
    return [float(part) for part in text.strip("[]").split(",") if part]
