def subtotal(prices: list[float]) -> float:
    return float(sum(prices))

def tax_total(total: float, rate: float) -> float:
    if rate < 0:
        raise ValueError('negative')
    return total * (1.0 + rate)
