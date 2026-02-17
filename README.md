# pure-python-deflate

minimal pure Python Deflate implementation for CTF and fun

## Install
```
pip install .
```

## Usage

```python
from pure_deflate import compress, decompress

compressed = compress(b"Hello")
print(f"{  compressed = }")
decompressed = decompress(compressed)
print(f"{decompressed = }")
```
