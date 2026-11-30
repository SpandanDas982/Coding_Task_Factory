from cart.pricing import apply_coupon

def test_coupon_valid():
    assert apply_coupon(100.0, 0.1, False) == 90.0

def test_coupon_expired():
    import pytest
    with pytest.raises(ValueError):
        apply_coupon(100.0, 0.1, True)
