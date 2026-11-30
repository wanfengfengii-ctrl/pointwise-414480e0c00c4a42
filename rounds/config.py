from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re


_DECIMAL_LITERAL = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')


class InvalidRoundConfig(ValueError):
    pass


@dataclass(frozen=True)
class RoundConfig:
    round_id: str
    opening_beat: int
    limit: Decimal


def require_identifier(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f'{field} must be nonempty printable text')
    return value


def is_beat(value) -> bool:
    return type(value) is int and value >= 0


def validate_round_config(round_id, opening_beat, limit) -> RoundConfig:
    try:
        require_identifier(round_id, 'round_id')
        if not is_beat(opening_beat):
            raise ValueError('opening_beat must be a nonnegative integer')
        if isinstance(limit, str) and _DECIMAL_LITERAL.fullmatch(limit):
            exact_limit = Decimal(limit)
        elif type(limit) is int or isinstance(limit, Decimal):
            exact_limit = Decimal(limit)
        else:
            raise ValueError('limit must be a decimal number')
        if not exact_limit.is_finite() or exact_limit < 0:
            raise ValueError('limit must be finite and nonnegative')
    except (ValueError, InvalidOperation) as error:
        raise InvalidRoundConfig(str(error)) from error
    return RoundConfig(round_id, opening_beat, exact_limit)
