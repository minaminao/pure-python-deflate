"""Pure-Python deflate (RFC 1951) compressor and decompressor.

This implements raw deflate streams (no zlib/gzip headers).
"""

from dataclasses import dataclass

__all__ = ["compress", "decompress", "DeflateError"]


class DeflateError(Exception):
    """Raised when a deflate stream is malformed or unsupported."""


# Length code tables (RFC 1951)
_LENGTH_BASE = [
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    13,
    15,
    17,
    19,
    23,
    27,
    31,
    35,
    43,
    51,
    59,
    67,
    83,
    99,
    115,
    131,
    163,
    195,
    227,
    258,
]

_LENGTH_EXTRA = [
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    0,
    1,
    1,
    1,
    1,
    2,
    2,
    2,
    2,
    3,
    3,
    3,
    3,
    4,
    4,
    4,
    4,
    5,
    5,
    5,
    5,
    0,
]

_DISTANCE_BASE = [
    1,
    2,
    3,
    4,
    5,
    7,
    9,
    13,
    17,
    25,
    33,
    49,
    65,
    97,
    129,
    193,
    257,
    385,
    513,
    769,
    1025,
    1537,
    2049,
    3073,
    4097,
    6145,
    8193,
    12289,
    16385,
    24577,
]

_DISTANCE_EXTRA = [
    0,
    0,
    0,
    0,
    1,
    1,
    2,
    2,
    3,
    3,
    4,
    4,
    5,
    5,
    6,
    6,
    7,
    7,
    8,
    8,
    9,
    9,
    10,
    10,
    11,
    11,
    12,
    12,
    13,
    13,
]


def _reverse_bits(code: int, length: int) -> int:
    out = 0
    for _ in range(length):
        out = (out << 1) | (code & 1)
        code >>= 1
    return out


@dataclass(frozen=True)
class _HuffmanTables:
    encode: dict[int, tuple[int, int]]
    decode: dict[tuple[int, int], int]
    max_bits: int


def _build_huffman(code_lengths: list[int]) -> _HuffmanTables:
    max_len = max(code_lengths, default=0)
    if max_len == 0:
        raise DeflateError("Empty Huffman tree")

    bl_count = [0] * (max_len + 1)
    for length in code_lengths:
        if length:
            bl_count[length] += 1

    next_code = [0] * (max_len + 1)
    code = 0
    for bits in range(1, max_len + 1):
        code = (code + bl_count[bits - 1]) << 1
        next_code[bits] = code

    encode: dict[int, tuple[int, int]] = {}
    decode: dict[tuple[int, int], int] = {}
    for symbol, length in enumerate(code_lengths):
        if length == 0:
            continue
        code = next_code[length]
        next_code[length] += 1
        rev = _reverse_bits(code, length)
        encode[symbol] = (rev, length)
        decode[(length, rev)] = symbol

    return _HuffmanTables(encode=encode, decode=decode, max_bits=max_len)


class _BitReader:
    __slots__ = ("_data", "_byte_pos", "_bit_pos")

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._byte_pos = 0
        self._bit_pos = 0

    def read_bits(self, count: int) -> int:
        if count == 0:
            return 0
        value = 0
        for i in range(count):
            if self._byte_pos >= len(self._data):
                raise DeflateError("Unexpected end of input")
            bit = (self._data[self._byte_pos] >> self._bit_pos) & 1
            value |= bit << i
            self._bit_pos += 1
            if self._bit_pos == 8:
                self._bit_pos = 0
                self._byte_pos += 1
        return value

    def align_to_byte(self) -> None:
        if self._bit_pos:
            self._bit_pos = 0
            self._byte_pos += 1

    def read_bytes(self, count: int) -> bytes:
        if count == 0:
            return b""
        start = self._byte_pos
        end = start + count
        if end > len(self._data):
            raise DeflateError("Unexpected end of input")
        self._byte_pos = end
        return self._data[start:end]


class _BitWriter:
    __slots__ = ("_buffer", "_bit_pos", "_current")

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._bit_pos = 0
        self._current = 0

    def write_bits(self, value: int, count: int) -> None:
        for i in range(count):
            bit = (value >> i) & 1
            self._current |= bit << self._bit_pos
            self._bit_pos += 1
            if self._bit_pos == 8:
                self._buffer.append(self._current)
                self._current = 0
                self._bit_pos = 0

    def align_to_byte(self) -> None:
        if self._bit_pos:
            self._buffer.append(self._current)
            self._current = 0
            self._bit_pos = 0

    def to_bytes(self) -> bytes:
        if self._bit_pos:
            self._buffer.append(self._current)
            self._current = 0
            self._bit_pos = 0
        return bytes(self._buffer)


def _decode_symbol(reader: _BitReader, tables: _HuffmanTables) -> int:
    code = 0
    for length in range(1, tables.max_bits + 1):
        code |= reader.read_bits(1) << (length - 1)
        symbol = tables.decode.get((length, code))
        if symbol is not None:
            return symbol
    raise DeflateError("Invalid Huffman code")


def _decode_length(reader: _BitReader, symbol: int) -> int:
    idx = symbol - 257
    if idx < 0 or idx >= len(_LENGTH_BASE):
        raise DeflateError("Invalid length code")
    base = _LENGTH_BASE[idx]
    extra_bits = _LENGTH_EXTRA[idx]
    if extra_bits:
        base += reader.read_bits(extra_bits)
    return base


def _decode_distance(reader: _BitReader, symbol: int) -> int:
    if symbol < 0 or symbol >= len(_DISTANCE_BASE):
        raise DeflateError("Invalid distance code")
    base = _DISTANCE_BASE[symbol]
    extra_bits = _DISTANCE_EXTRA[symbol]
    if extra_bits:
        base += reader.read_bits(extra_bits)
    return base


def _encode_length(length: int) -> tuple[int, int, int]:
    if length < 3 or length > 258:
        raise DeflateError("Invalid match length")
    for idx, base in enumerate(_LENGTH_BASE):
        extra = _LENGTH_EXTRA[idx]
        max_len = base + (1 << extra) - 1
        if length <= max_len:
            return 257 + idx, length - base, extra
    raise DeflateError("Invalid match length")


def _encode_distance(distance: int) -> tuple[int, int, int]:
    if distance < 1 or distance > 32768:
        raise DeflateError("Invalid match distance")
    for idx, base in enumerate(_DISTANCE_BASE):
        extra = _DISTANCE_EXTRA[idx]
        max_dist = base + (1 << extra) - 1
        if distance <= max_dist:
            return idx, distance - base, extra
    raise DeflateError("Invalid match distance")


def _fixed_huffman_tables() -> tuple[_HuffmanTables, _HuffmanTables]:
    lit_len_lengths = [0] * 288
    for i in range(0, 144):
        lit_len_lengths[i] = 8
    for i in range(144, 256):
        lit_len_lengths[i] = 9
    for i in range(256, 280):
        lit_len_lengths[i] = 7
    for i in range(280, 288):
        lit_len_lengths[i] = 8

    dist_lengths = [5] * 32
    return _build_huffman(lit_len_lengths), _build_huffman(dist_lengths)


_FIXED_LITLEN, _FIXED_DIST = _fixed_huffman_tables()


def _read_dynamic_tables(reader: _BitReader) -> tuple[_HuffmanTables, _HuffmanTables]:
    hlit = reader.read_bits(5) + 257
    hdist = reader.read_bits(5) + 1
    hclen = reader.read_bits(4) + 4

    order = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]
    code_lengths = [0] * 19
    for i in range(hclen):
        code_lengths[order[i]] = reader.read_bits(3)

    code_length_tables = _build_huffman(code_lengths)

    total = hlit + hdist
    lengths: list[int] = []
    while len(lengths) < total:
        symbol = _decode_symbol(reader, code_length_tables)
        if symbol <= 15:
            lengths.append(symbol)
        elif symbol == 16:
            if not lengths:
                raise DeflateError("Repeat with no previous length")
            repeat = reader.read_bits(2) + 3
            lengths.extend([lengths[-1]] * repeat)
        elif symbol == 17:
            repeat = reader.read_bits(3) + 3
            lengths.extend([0] * repeat)
        elif symbol == 18:
            repeat = reader.read_bits(7) + 11
            lengths.extend([0] * repeat)
        else:
            raise DeflateError("Invalid code length symbol")

    lit_len_lengths = lengths[:hlit]
    dist_lengths = lengths[hlit : hlit + hdist]

    if not any(dist_lengths):
        raise DeflateError("Invalid distance tree")

    return _build_huffman(lit_len_lengths), _build_huffman(dist_lengths)


def decompress(data: bytes) -> bytes:
    """Decompress a raw deflate stream."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes-like")
    reader = _BitReader(bytes(data))
    output = bytearray()

    while True:
        bfinal = reader.read_bits(1)
        btype = reader.read_bits(2)

        if btype == 0:
            reader.align_to_byte()
            length = reader.read_bits(16)
            nlength = reader.read_bits(16)
            if length ^ 0xFFFF != nlength:
                raise DeflateError("Stored block length check failed")
            output.extend(reader.read_bytes(length))
        elif btype == 1:
            lit_len_tables = _FIXED_LITLEN
            dist_tables = _FIXED_DIST
            _inflate_block(reader, output, lit_len_tables, dist_tables)
        elif btype == 2:
            lit_len_tables, dist_tables = _read_dynamic_tables(reader)
            _inflate_block(reader, output, lit_len_tables, dist_tables)
        else:
            raise DeflateError("Invalid block type")

        if bfinal:
            break

    return bytes(output)


def _inflate_block(
    reader: _BitReader,
    output: bytearray,
    lit_len_tables: _HuffmanTables,
    dist_tables: _HuffmanTables,
) -> None:
    while True:
        symbol = _decode_symbol(reader, lit_len_tables)
        if symbol < 256:
            output.append(symbol)
            continue
        if symbol == 256:
            break

        length = _decode_length(reader, symbol)
        dist_symbol = _decode_symbol(reader, dist_tables)
        distance = _decode_distance(reader, dist_symbol)

        if distance > len(output):
            raise DeflateError("Distance exceeds output size")

        start = len(output) - distance
        for i in range(length):
            output.append(output[start + i])


def compress(data: bytes, *, level: int = 6) -> bytes:
    """Compress data into a raw deflate stream using fixed Huffman codes."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes-like")

    data_bytes = bytes(data)
    tokens = _lz77_tokens(data_bytes, level=level)

    writer = _BitWriter()
    writer.write_bits(1, 1)  # BFINAL
    writer.write_bits(0b01, 2)  # BTYPE = fixed Huffman

    for token in tokens:
        if token[0] == "l":
            literal = token[1]
            code, code_bits = _FIXED_LITLEN.encode[literal]
            writer.write_bits(code, code_bits)
        else:
            length, distance = token[1], token[2]
            length_code, length_extra, length_extra_bits = _encode_length(length)
            code, code_bits = _FIXED_LITLEN.encode[length_code]
            writer.write_bits(code, code_bits)
            if length_extra_bits:
                writer.write_bits(length_extra, length_extra_bits)

            dist_code, dist_extra, dist_extra_bits = _encode_distance(distance)
            dist_bits, dist_len = _FIXED_DIST.encode[dist_code]
            writer.write_bits(dist_bits, dist_len)
            if dist_extra_bits:
                writer.write_bits(dist_extra, dist_extra_bits)

    end_code, end_bits = _FIXED_LITLEN.encode[256]
    writer.write_bits(end_code, end_bits)
    return writer.to_bytes()


def _lz77_tokens(data: bytes, *, level: int) -> list[tuple[str, int, int]]:
    window_size = 32768
    min_match = 3
    max_match = 258

    if level <= 1:
        max_chain = 8
    elif level <= 4:
        max_chain = 32
    else:
        max_chain = 64

    positions: dict[bytes, list[int]] = {}
    tokens: list[tuple[str, int, int]] = []

    n = len(data)
    pos = 0
    while pos < n:
        best_len = 0
        best_dist = 0

        if pos + min_match <= n:
            key = data[pos : pos + min_match]
            candidates = positions.get(key)
            if candidates:
                for candidate in reversed(candidates[-max_chain:]):
                    dist = pos - candidate
                    if dist > window_size or dist <= 0:
                        continue
                    max_len = min(max_match, n - pos)
                    length = 0
                    while length < max_len and data[candidate + length] == data[pos + length]:
                        length += 1
                    if length >= min_match and length > best_len:
                        best_len = length
                        best_dist = dist
                        if length == max_match:
                            break

        if best_len >= min_match:
            tokens.append(("m", best_len, best_dist))
            end = pos + best_len
            for p in range(pos, end):
                if p + min_match <= n:
                    k = data[p : p + min_match]
                    lst = positions.setdefault(k, [])
                    lst.append(p)
                    if len(lst) > 256:
                        del lst[:-256]
            pos = end
        else:
            tokens.append(("l", data[pos], 0))
            if pos + min_match <= n:
                k = data[pos : pos + min_match]
                lst = positions.setdefault(k, [])
                lst.append(pos)
                if len(lst) > 256:
                    del lst[:-256]
            pos += 1

    return tokens
