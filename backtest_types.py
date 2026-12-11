"""Shared validation and UTC date primitives for all backtest entry points."""
from datetime import datetime, timezone
import math

class InputError(ValueError):
    pass


def number(value, label, low, high):
    if isinstance(value, bool):
        raise InputError(f'{label}에 올바른 숫자를 입력해 주세요.')
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise InputError(f'{label}에 올바른 숫자를 입력해 주세요.')
    if not math.isfinite(n) or not low <= n <= high:
        raise InputError(f'{label}은 {low:g}~{high:g} 범위여야 합니다.')
    return n


def timestamp(d):
    return int(datetime.combine(d, datetime.min.time(), timezone.utc).timestamp())
