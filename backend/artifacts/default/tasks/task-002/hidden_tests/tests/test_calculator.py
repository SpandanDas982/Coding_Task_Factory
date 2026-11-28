import pytest
from taskcalc.calculator import evaluate_rpn

def test_evaluate_rpn():
    # Basic arithmetic
    assert evaluate_rpn("2 3 +") == pytest.approx(5.0)
    assert evaluate_rpn("10 2 -") == pytest.approx(8.0)
    assert evaluate_rpn("4 5 *") == pytest.approx(20.0)
    assert evaluate_rpn("15 3 /") == pytest.approx(5.0)

    # Complex expression
    assert evaluate_rpn("2 3 + 4 *") == pytest.approx(20.0)
    assert evaluate_rpn("1 2 + 3 4 + *") == pytest.approx(21.0)

    # Negative numbers
    assert evaluate_rpn("-2 3 +") == pytest.approx(1.0)
    assert evaluate_rpn("5 -3 -") == pytest.approx(8.0)

    # Mixed operations
    assert evaluate_rpn("10 2 / 3 +") == pytest.approx(8.0)
    assert evaluate_rpn("1 2 3 + *") == pytest.approx(5.0)

    # Whitespace handling
    assert evaluate_rpn("  2  3  +  ") == pytest.approx(5.0)
    assert evaluate_rpn("2 3 + 4 5 + *") == pytest.approx(45.0)


def test_evaluate_rpn_errors():
    # Empty expression
    with pytest.raises(ValueError, match="expression must not be empty"):
        evaluate_rpn("")

    # Insufficient operands
    with pytest.raises(ValueError, match="insufficient operands for operator '\+'"):
        evaluate_rpn("+")
    with pytest.raises(ValueError, match="insufficient operands for operator '\+'"):
        evaluate_rpn("2 +")

    # Division by zero
    with pytest.raises(ValueError, match="division by zero"):
        evaluate_rpn("1 0 /")

    # Invalid operator
    with pytest.raises(ValueError, match="invalid operator"):
        evaluate_rpn("2 3 #")

    # Invalid token (non-numeric, non-operator)
    with pytest.raises(ValueError, match="invalid token"):
        evaluate_rpn("2 3 x")

    # Multiple consecutive operators
    with pytest.raises(ValueError, match="insufficient operands for operator '\+'"):
        evaluate_rpn("2 + +")

    # Trailing/leading whitespace
    with pytest.raises(ValueError, match="expression must not be empty"):
        evaluate_rpn(" ")
    with pytest.raises(ValueError, match="insufficient operands for operator '\+'"):
        evaluate_rpn("  2 +  ")
