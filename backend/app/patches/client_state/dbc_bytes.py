"""WDBC 字节流原语：读头、取 ID 列与逐行摘要，供合并与行保全校验比对。"""

from __future__ import annotations

import hashlib
import struct

from app.dbc.reader import WDBC_HEADER_SIZE


def dbc_shape(data: bytes) -> tuple[int, int, int] | None:
    """读取 WDBC 头：(记录数, 字段数, 记录长度)；非 WDBC 返回 None。"""
    if len(data) < WDBC_HEADER_SIZE or data[:4] != b"WDBC":
        return None
    record_count, field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    return record_count, field_count, record_size


def dbc_ids(data: bytes) -> set[int]:
    """读取 WDBC 全部记录的 ID 列（第 0 字段）。"""
    if len(data) < WDBC_HEADER_SIZE or data[:4] != b"WDBC":
        return set()
    record_count, _field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    ids: set[int] = set()
    for index in range(record_count):
        offset = WDBC_HEADER_SIZE + index * record_size
        if offset + 4 > len(data):
            break
        ids.add(struct.unpack_from("<I", data, offset)[0])
    return ids


def dbc_row_digests(data: bytes) -> dict[int, bytes]:
    """每行记录的 8 字节摘要（ID → 摘要），用于比对同 ID 行的内容。

    只留摘要不留整行：Spell.dbc 有 5 万行、每行 936 字节，整行留着太占内存。
    """
    if len(data) < WDBC_HEADER_SIZE or data[:4] != b"WDBC":
        return {}
    record_count, _field_count, record_size, _ = struct.unpack_from("<4I", data, 4)
    digests: dict[int, bytes] = {}
    for index in range(record_count):
        offset = WDBC_HEADER_SIZE + index * record_size
        if offset + record_size > len(data):
            break
        rid = struct.unpack_from("<I", data, offset)[0]
        digests[rid] = hashlib.blake2b(data[offset : offset + record_size], digest_size=8).digest()
    return digests
