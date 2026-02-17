"""
Challenge:
https://github.com/SECCON/SECCON2019_online_CTF/tree/master/misc/tanuki/files

Change `_inflate_block` function like the following:

@@ -412,6 +412,7 @@ def _inflate_block(
     lit_len_tables: _HuffmanTables,
     dist_tables: _HuffmanTables,
 ) -> None:
+    count = {}
     while True:
         symbol = _decode_symbol(reader, lit_len_tables)
         if symbol < 256:
@@ -424,6 +425,10 @@ def _inflate_block(
         dist_symbol = _decode_symbol(reader, dist_tables)
         distance = _decode_distance(reader, dist_symbol)
 
+        count[(symbol, length, distance)] = count.get((symbol, length, distance), 0) + 1
+        if count[(symbol, length, distance)] > 5:
+            continue
+
         if distance > len(output):
             raise DeflateError("Distance exceeds output size")
"""

from pure_deflate import decompress
from zlib import decompress as zlib_decompress

filename = "tanuki.txt.gz.gz.gz.gz.gz.gz.gz.gz.gz.gz.gz.gz"
count = filename.count(".gz")
data = open(filename, "rb").read()

#### Sanity Check
try:
    zlib_decompress(data, wbits=16+15)
except:
    print("Not gzip format")

print("header:", data[:10].hex())
print("FLG:", data[3])
print("footer:", data[-8:].hex())

raw_data = data[10 + len(filename.removesuffix(".gz")) + 1:-8]

try:
    decompressed = zlib_decompress(raw_data, wbits=-15) # -15 is the raw deflate format, without gzip header and footer
except:
    print("Not raw deflate format")
#### End of Sanity Check

filename = filename.removesuffix(".gz")


for _ in range(count):
    filename = filename.removesuffix(".gz")
    decompressed = decompress(raw_data)
    raw_data = decompressed[10 + len(filename) + 1:-8]
    print(len(raw_data), raw_data[:100])

flag = b""
for c in raw_data:
    if 32 <= c < 127:
        flag += bytes([c])
print(flag) # b'SECCON{D3FLaT3_1s_s0_COMPLEX,_B4by!}'
