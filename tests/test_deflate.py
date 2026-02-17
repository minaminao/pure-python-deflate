import random
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pure_deflate


def zlib_raw_compress(data: bytes, level: int = 6) -> bytes:
    compressor = zlib.compressobj(level=level, wbits=-15)
    return compressor.compress(data) + compressor.flush()


def zlib_raw_decompress(data: bytes) -> bytes:
    return zlib.decompress(data, wbits=-15)


class TestDeflateInterop(unittest.TestCase):
    def _samples(self) -> list[bytes]:
        rng = random.Random(12345)
        samples = [
            b"",
            b"a",
            b"hello",
            b"hello hello hello!",
            bytes(range(256)),
            b"abcd" * 1024,
            bytes(rng.randrange(0, 256) for _ in range(4096)),
        ]
        for size in [1, 2, 3, 4, 5, 7, 15, 31, 63, 127, 255, 512, 1024]:
            samples.append(bytes(rng.randrange(0, 256) for _ in range(size)))
        return samples

    def test_roundtrip_self(self) -> None:
        for data in self._samples():
            with self.subTest(size=len(data)):
                compressed = pure_deflate.compress(data)
                restored = pure_deflate.decompress(compressed)
                self.assertEqual(restored, data)

    def test_vs_zlib_decompress(self) -> None:
        for data in self._samples():
            for level in [1, 6, 9]:
                with self.subTest(size=len(data), level=level):
                    compressed = zlib_raw_compress(data, level=level)
                    restored = pure_deflate.decompress(compressed)
                    self.assertEqual(restored, data)

    def test_vs_zlib_compress(self) -> None:
        for data in self._samples():
            with self.subTest(size=len(data)):
                compressed = pure_deflate.compress(data)
                restored = zlib_raw_decompress(compressed)
                self.assertEqual(restored, data)


if __name__ == "__main__":
    unittest.main()
