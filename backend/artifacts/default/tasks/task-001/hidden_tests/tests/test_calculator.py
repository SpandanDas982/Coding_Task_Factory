import pytest
from itertools import chain
from taskcalc.calculator import compute_stats, SummaryStats


def test_compute_stats_single_value():
    """Test compute_stats with a single value: mean = value, stddev = 0.0."""
    result = compute_stats([5.0])
    assert result.count == 1
    assert result.total == 5.0
    assert result.mean == 5.0
    assert result.minimum == 5.0
    assert result.maximum == 5.0
    assert result.stddev == 0.0


def test_compute_stats_duplicate_values():
    """Test compute_stats with duplicate values: statistics reflect all occurrences."""
    values = [2, 2, 4, 4, 4, 5, 5, 7]
    result = compute_stats(values)
    assert result.count == 8
    assert result.total == 38.0
    assert result.mean == 4.75
    assert result.minimum == 2.0
    assert result.maximum == 7.0
    assert result.stddev == pytest.approx(1.75, abs=1e-9)


def test_compute_stats_negative_numbers():
    """Test compute_stats with negative numbers: statistics computed correctly."""
    values = [-3, -1, 0, 2, 5]
    result = compute_stats(values)
    assert result.count == 5
    assert result.total == 3.0
    assert result.mean == 0.6
    assert result.minimum == -3.0
    assert result.maximum == 5.0
    assert result.stddev == pytest.approx(2.53, abs=1e-2)


def test_compute_stats_empty_input():
    """Test that empty input raises ValueError with correct message."""
    with pytest.raises(ValueError, match="values must not be empty"):
        compute_stats([])


def test_compute_stats_simple_sequence():
    """Test compute_stats with a simple sequence: [2, 4, 4, 4, 5, 5, 7, 9] -> stddev=2.0."""
    values = [2, 4, 4, 4, 5, 5, 7, 9]
    result = compute_stats(values)
    assert result.count == 8
    assert result.total == 40.0
    assert result.mean == 5.0
    assert result.minimum == 2.0
    assert result.maximum == 9.0
    assert result.stddev == 2.0


def test_compute_stats_iterable():
    """Test compute_stats with a generator (non-list iterable)."""
    values = (x for x in [1, 2, 3])
    result = compute_stats(values)
    assert result.count == 3
    assert result.total == 6.0
    assert result.mean == 2.0
    assert result.minimum == 1.0
    assert result.maximum == 3.0
    assert result.stddev == pytest.approx(0.8164965809, abs=1e-9)


def test_compute_stats_mixed_types():
    """Test compute_stats with mixed int/float values; all converted to float."""
    values = [1, 2.5, 3, 4.0]
    result = compute_stats(values)
    assert result.count == 4
    assert result.total == 10.5
    assert result.mean == 2.625
    assert result.minimum == 1.0
    assert result.maximum == 4.0
    assert result.stddev == pytest.approx(1.154700538, abs=1e-9)


def test_compute_stats_large_numbers():
    """Test compute_stats with large numbers to ensure no overflow or precision loss."""
    values = [1e9, 2e9, 3e9]
    result = compute_stats(values)
    assert result.count == 3
    assert result.total == 6e9
    assert result.mean == 2e9
    assert result.minimum == 1e9
    assert result.maximum == 3e9
    assert result.stddev == pytest.approx(0.8164965809e9, abs=1e-1)
