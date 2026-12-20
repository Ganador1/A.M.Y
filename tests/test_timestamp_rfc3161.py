#!/usr/bin/env python3
"""Tests for RFC 3161 timestamping and anchor generation."""
from __future__ import annotations

import base64
import pytest
from pathlib import Path
from core.timestamp import (
    create_timestamp_query,
    format_in_toto_anchor,
    TimestampError,
)


def test_create_timestamp_query_bytes():
    data = b"test_packet_bytes_for_timestamping"
    tsq = create_timestamp_query(data)
    assert len(tsq) > 0
    # DER sequence starts with 0x30
    assert tsq[0] == 0x30


def test_create_timestamp_query_file(tmp_path):
    f = tmp_path / "artifact.tar"
    f.write_bytes(b"tar_content_12345")
    tsq = create_timestamp_query(f)
    assert len(tsq) > 0
    assert tsq[0] == 0x30


def test_format_in_toto_anchor():
    fake_tsr = b"fake_tsr_token_bytes"
    root_hash = "a" * 64
    anchor = format_in_toto_anchor(fake_tsr, root_hash)
    assert anchor["type"] == "rfc3161"
    assert anchor["canonical_root"] == root_hash
    assert anchor["proof"] == base64.b64encode(fake_tsr).decode("ascii")
