def subtotal(prices: list[float]) -> float:
    return float(sum(prices))

def apply_coupon(total: float, pct: float, expired: bool = False) -> float:
    if expired:
        raise ValueError('expired')
    return total * (1.0 - pct)
