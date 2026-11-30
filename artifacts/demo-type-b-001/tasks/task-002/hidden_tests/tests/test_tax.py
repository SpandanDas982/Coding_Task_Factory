from cart.pricing import tax_total

def test_tax():
    assert tax_total(100.0, 0.1) == pytest.approx(110.0)
