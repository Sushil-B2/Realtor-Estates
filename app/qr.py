"""Server-side QR code for the two-step sign-in set-up, rendered as SVG (docs/58 §6).

Written for this app, so no third-party code is copied and no dependency is added.
It follows ISO/IEC 18004: byte mode, error correction level M, versions 1 to 10
(about 213 bytes). A setup link is about 150 bytes, so the limit is never reached in
practice; a longer text raises ValueError instead of being cut short.

The SVG contains only a white background and one black path of square modules. It has
no script, no text and no external reference. Tests compare the matrix with an independent
encoder whenever that encoder is installed (see tests/test_qr_svg.py).
"""
from __future__ import annotations

# version: (total codewords, error codewords per block, [(blocks, data codewords per block), ...])
# Error correction level M only.
_EC_M = {
    1: (26, 10, [(1, 16)]),
    2: (44, 16, [(1, 28)]),
    3: (70, 26, [(1, 44)]),
    4: (100, 18, [(2, 32)]),
    5: (134, 24, [(2, 43)]),
    6: (172, 16, [(4, 27)]),
    7: (196, 18, [(4, 31)]),
    8: (242, 22, [(2, 38), (2, 39)]),
    9: (292, 22, [(3, 36), (2, 37)]),
    10: (346, 26, [(4, 43), (1, 44)]),
}
_ALIGN = {
    1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30],
    6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
}
_MASKS = (
    lambda i, j: (i + j) % 2 == 0,
    lambda i, j: i % 2 == 0,
    lambda i, j: j % 3 == 0,
    lambda i, j: (i + j) % 3 == 0,
    lambda i, j: (i // 2 + j // 3) % 2 == 0,
    lambda i, j: (i * j) % 2 + (i * j) % 3 == 0,
    lambda i, j: ((i * j) % 2 + (i * j) % 3) % 2 == 0,
    lambda i, j: ((i + j) % 2 + (i * j) % 3) % 2 == 0,
)
_FORMAT_GEN = 0x537
_FORMAT_MASK = 0x5412
_VERSION_GEN = 0x1F25
_EC_BITS_M = 0b00

# GF(256) with the QR primitive polynomial 0x11D.
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gmul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _poly_mul(p: list[int], q: list[int]) -> list[int]:
    out = [0] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        for j, b in enumerate(q):
            out[i + j] ^= _gmul(a, b)
    return out


def _rs_remainder(data: list[int], degree: int) -> list[int]:
    gen = [1]
    for i in range(degree):
        gen = _poly_mul(gen, [1, _EXP[i]])
    rem = [0] * degree
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        for i in range(degree):
            rem[i] ^= _gmul(gen[i + 1], factor)
    return rem


def _data_codewords(version: int) -> int:
    return sum(blocks * d for blocks, d in _EC_M[version][2])


def _count_bits(version: int) -> int:
    return 8 if version <= 9 else 16


def _pick_version(nbytes: int) -> int:
    for v in range(1, 11):
        cap = (_data_codewords(v) * 8 - 4 - _count_bits(v)) // 8
        if nbytes <= cap:
            return v
    raise ValueError("text is too long for the QR versions this app supports")


def _codewords(data: bytes, version: int) -> list[int]:
    total, ec, groups = _EC_M[version]
    cap_bits = _data_codewords(version) * 8
    if len(data) > (cap_bits - 4 - _count_bits(version)) // 8:
        raise ValueError("text is too long for this QR version")
    bits = "0100" + format(len(data), f"0{_count_bits(version)}b") + "".join(format(b, "08b") for b in data)
    bits += "0" * min(4, cap_bits - len(bits))
    bits += "0" * ((8 - len(bits) % 8) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    k = 0
    while len(words) < cap_bits // 8:
        words.append(pad[k % 2])
        k += 1
    blocks: list[list[int]] = []
    pos = 0
    for count, dlen in groups:
        for _ in range(count):
            blocks.append(words[pos:pos + dlen])
            pos += dlen
    ecs = [_rs_remainder(b, ec) for b in blocks]
    out: list[int] = []
    for i in range(max(len(b) for b in blocks)):
        for b in blocks:
            if i < len(b):
                out.append(b[i])
    for i in range(ec):
        for e in ecs:
            out.append(e[i])
    assert len(out) == total, (len(out), total)
    return out


def _format_bits(mask: int) -> int:
    data = (_EC_BITS_M << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * _FORMAT_GEN)
    return ((data << 10) | rem) ^ _FORMAT_MASK


def _version_bits(version: int) -> int:
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * _VERSION_GEN)
    return (version << 12) | rem


def _build(version: int, words: list[int], mask: int) -> tuple[list[list[bool]], list[list[bool]]]:
    size = 17 + 4 * version
    mods = [[False] * size for _ in range(size)]
    fn = [[False] * size for _ in range(size)]

    def put(r: int, c: int, dark: bool) -> None:
        mods[r][c] = dark
        fn[r][c] = True

    # Finder patterns with separators.
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < size and 0 <= c < size:
                    inside = 0 <= dr <= 6 and 0 <= dc <= 6
                    dark = inside and (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                    put(r, c, dark)
    # Timing patterns.
    for i in range(8, size - 8):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    # Alignment patterns, except where they would sit on a finder.
    centres = _ALIGN[version]
    for r in centres:
        for c in centres:
            if (r <= 8 and c <= 8) or (r <= 8 and c >= size - 8) or (r >= size - 8 and c <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    put(r + dr, c + dc, max(abs(dr), abs(dc)) != 1)
    # Reserve the format areas and set the always-dark module.
    fmt = _format_bits(mask)
    bit = lambda n: bool((fmt >> n) & 1)  # noqa: E731
    for i in range(6):
        put(i, 8, bit(i))
    put(7, 8, bit(6))
    put(8, 8, bit(7))
    put(8, 7, bit(8))
    for i in range(9, 15):
        put(8, 14 - i, bit(i))
    for i in range(8):
        put(8, size - 1 - i, bit(i))
    for i in range(8, 15):
        put(size - 15 + i, 8, bit(i))
    put(size - 8, 8, True)
    # Version information (version 7 and above).
    if version >= 7:
        vb = _version_bits(version)
        for i in range(18):
            b = bool((vb >> i) & 1)
            a = size - 11 + i % 3
            d = i // 3
            put(d, a, b)
            put(a, d, b)
    # Data and error codewords, zig-zag from the bottom right.
    stream = [(w >> (7 - k)) & 1 for w in words for k in range(8)]
    idx = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        upward = ((right + 1) & 2) == 0
        for vert in range(size):
            row = size - 1 - vert if upward else vert
            for j in range(2):
                c = right - j
                if not fn[row][c] and idx < len(stream):
                    mods[row][c] = bool(stream[idx])
                    idx += 1
        right -= 2
    # Apply the mask to data modules only.
    test = _MASKS[mask]
    for r in range(size):
        for c in range(size):
            if not fn[r][c] and test(r, c):
                mods[r][c] = not mods[r][c]
    return mods, fn


def _penalty(mods: list[list[bool]]) -> int:
    size = len(mods)
    score = 0
    # Rule 1: runs of five or more of one colour, in rows and columns.
    lines = [row for row in mods] + [[mods[r][c] for r in range(size)] for c in range(size)]
    for line in lines:
        run = 1
        for k in range(1, size):
            if line[k] == line[k - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    # Rule 2: 2x2 blocks of one colour.
    for r in range(size - 1):
        for c in range(size - 1):
            v = mods[r][c]
            if v == mods[r][c + 1] == mods[r + 1][c] == mods[r + 1][c + 1]:
                score += 3
    # Rule 3: finder-like patterns 1:1:3:1:1 with four light modules beside them.
    pat = [True, False, True, True, True, False, True]
    light = [False] * 4
    for line in lines:
        bits = [bool(x) for x in line]
        for k in range(size - 6):
            if bits[k:k + 7] == pat:
                before = bits[k - 4:k] if k >= 4 else None
                after = bits[k + 7:k + 11]
                if before is not None and before == light:
                    score += 40
                if after == light and len(after) == 4:
                    score += 40
    # Rule 4: proportion of dark modules.
    dark = sum(sum(1 for v in row if v) for row in mods)
    total = size * size
    k = -(-abs(dark * 20 - total * 10) // total) - 1
    score += 10 * max(k, 0)
    return score


def matrix(text: str, *, mask: int | None = None) -> list[list[bool]]:
    """The dark modules of the QR code for `text` (True = dark), without a quiet zone."""
    data = text.encode("utf-8")
    version = _pick_version(len(data))
    words = _codewords(data, version)
    best = None
    for m in ([mask] if mask is not None else range(8)):
        mods, _fn = _build(version, words, m)
        score = _penalty(mods)
        if best is None or score < best[0]:
            best = (score, mods)
    return best[1]


def to_svg(text: str, *, label: str = "QR code", border: int = 4, mask: int | None = None) -> str:
    """A complete SVG element for `text`, with a 4-module quiet zone on every side."""
    grid = matrix(text, mask=mask)
    size = len(grid)
    parts: list[str] = []
    for y, row in enumerate(grid):
        x = 0
        while x < size:
            if row[x]:
                start = x
                while x < size and row[x]:
                    x += 1
                run = x - start
                parts.append(f"M{start + border},{y + border}h{run}v1h-{run}z")
            else:
                x += 1
    edge = size + 2 * border
    safe_label = label.replace("&", "and").replace("<", "").replace(">", "").replace('"', "")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {edge} {edge}" width="{edge * 4}" '
        f'height="{edge * 4}" role="img" aria-label="{safe_label}" shape-rendering="crispEdges">'
        f'<rect width="{edge}" height="{edge}" fill="#ffffff"/>'
        f'<path fill="#000000" d="{"".join(parts)}"/></svg>'
    )
