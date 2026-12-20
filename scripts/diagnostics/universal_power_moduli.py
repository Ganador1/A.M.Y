#!/usr/bin/env python3
"""Generate exact observations for universal power-congruence moduli."""
from __future__ import annotations

import argparse
import json
import math
from typing import Any


def primes_up_to(limit: int) -> list[int]:
    if limit < 2:
        return []
    sieve = bytearray(b"\x01") * (limit + 1)
    sieve[0:2] = b"\x00\x00"
    for candidate in range(2, math.isqrt(limit) + 1):
        if sieve[candidate]:
            start = candidate * candidate
            sieve[start : limit + 1 : candidate] = b"\x00" * (
                ((limit - start) // candidate) + 1
            )
    return [value for value in range(2, limit + 1) if sieve[value]]


def predicted_modulus(exponent: int) -> int:
    if exponent < 2:
        raise ValueError("exponent must be at least two")
    product = 1
    for prime in primes_up_to(exponent):
        if (exponent - 1) % (prime - 1) == 0:
            product *= prime
    return product


def observed_gcd(exponent: int, bound: int) -> int:
    if bound < 1:
        raise ValueError("bound must be positive")
    result = 0
    for integer in range(-bound, bound + 1):
        result = math.gcd(result, abs(pow(integer, exponent) - integer))
    return result


def first_strengthening_counterexample(
    exponent: int,
    modulus: int,
    *,
    bound: int,
) -> int | None:
    strengthened = modulus * 2
    ordered = [0, *range(1, bound + 1)]
    ordered.extend(-value for value in range(1, bound + 1))
    return next(
        (
            integer
            for integer in ordered
            if (pow(integer, exponent) - integer) % strengthened != 0
        ),
        None,
    )


def build_dataset(
    *,
    max_exponent: int,
    integer_bound: int,
    mode: str,
) -> dict[str, Any]:
    if max_exponent < 2:
        raise ValueError("max_exponent must be at least two")
    if mode not in {"observations", "verify"}:
        raise ValueError("mode must be observations or verify")
    rows = []
    all_rows_match = True
    for exponent in range(2, max_exponent + 1):
        observed = observed_gcd(exponent, integer_bound)
        row: dict[str, Any] = {
            "exponent": exponent,
            "observed_gcd": observed,
        }
        if mode == "verify":
            predicted = predicted_modulus(exponent)
            matches = observed == predicted
            all_rows_match = all_rows_match and matches
            row.update(
                {
                    "predicted_modulus": predicted,
                    "matches_prime_product_formula": matches,
                    "counterexample_to_double_modulus": (
                        first_strengthening_counterexample(
                            exponent,
                            predicted,
                            bound=integer_bound,
                        )
                    ),
                }
            )
        rows.append(row)
    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "mode": mode,
        "integer_interval": [-integer_bound, integer_bound],
        "exponent_interval": [2, max_exponent],
        "rows": rows,
        "universal_claim_verified": False,
    }
    if mode == "verify":
        payload["all_rows_match"] = all_rows_match
        payload["formula_under_test"] = (
            "product of primes p such that (p - 1) divides (k - 1)"
        )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-exponent", type=int, default=96)
    parser.add_argument("--integer-bound", type=int, default=512)
    parser.add_argument("--mode", choices=("observations", "verify"), default="observations")
    args = parser.parse_args()
    print(
        json.dumps(
            build_dataset(
                max_exponent=args.max_exponent,
                integer_bound=args.integer_bound,
                mode=args.mode,
            ),
            ensure_ascii=False,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
