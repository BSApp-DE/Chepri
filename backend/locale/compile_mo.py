"""Compile locale/*/LC_MESSAGES/django.po to .mo without GNU gettext (msgfmt).

Supports the simple subset used here (msgid/msgstr pairs, no plurals/msgctxt).
Usage: python locale/compile_mo.py
"""

import ast
import struct
from pathlib import Path


def parse(po: str) -> dict[str, str]:
    messages: dict[str, str] = {}
    key = cur = None
    ids = strs = ''
    section = None

    def flush():
        if section is not None and (ids or strs or key is not None):
            messages[ids] = strs

    for line in po.splitlines():
        line = line.strip()
        if line.startswith('msgid '):
            flush()
            section, ids, strs = 'id', ast.literal_eval(line[6:]), ''
            key = True
        elif line.startswith('msgstr '):
            section, strs = 'str', ast.literal_eval(line[7:])
        elif line.startswith('"'):
            if section == 'id':
                ids += ast.literal_eval(line)
            elif section == 'str':
                strs += ast.literal_eval(line)
    flush()
    return {k: v for k, v in messages.items() if v or k == ''}


def write_mo(messages: dict[str, str], path: Path) -> None:
    items = sorted(messages.items())
    ids = b''
    strs = b''
    offsets = []
    for k, v in items:
        kb, vb = k.encode(), v.encode()
        offsets.append((len(ids), len(kb), len(strs), len(vb)))
        ids += kb + b'\0'
        strs += vb + b'\0'
    n = len(items)
    keystart = 7 * 4 + 16 * n
    valuestart = keystart + len(ids)
    out = struct.pack('<Iiiiiii', 0x950412DE, 0, n, 28, 28 + 8 * n, 0, 0)
    out += b''.join(struct.pack('<ii', l, keystart + o) for o, l, _, _ in offsets)
    out += b''.join(struct.pack('<ii', l, valuestart + o) for _, _, o, l in offsets)
    path.write_bytes(out + ids + strs)


if __name__ == '__main__':
    for po in Path(__file__).parent.glob('*/LC_MESSAGES/django.po'):
        write_mo(parse(po.read_text(encoding='utf-8')), po.with_suffix('.mo'))
        print('compiled', po)
