"""Rebuild Book.ttf from the v2.8.0 face and ARCJP resource 2 of higesho's v1.5.
Usage: python tools/extend-book-japanese.py Book-2.8.0.ttf ArcJP.ttf output.ttf
Requires fontTools. Both inputs are OFL 1.1. Keep FONT-LICENSE.txt with the result.
"""
import hashlib
from pathlib import Path
import sys
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.recordingPen import DecomposingRecordingPen


def read(path, sha):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != sha:
        raise ValueError(f"Unexpected font: {path}")
    return TTFont(path, recalcTimestamp=False)


def main(book, arcjp, output):
    base = read(book, '19e72cd8d595fae5bd74a5206f5d938512e1183d4fed7abb1ec1be1d7efa5f88')
    donor = read(arcjp, '6101da1e5bb2ed66c8ce721810e1bb93afa2a567ab69d7e733cde6962b1c87b2')
    assert donor['head'].unitsPerEm == base['head'].unitsPerEm == 1000
    glyphs = donor.getGlyphSet()
    points = dict(donor.getBestCmap())
    points[0x301C] = points[0xFF5E]  # EUC-JP wave dash
    additions = {}
    for cp in sorted(points.keys() - base.getBestCmap().keys()):
        src = points[cp]
        name = f'arcjp{cp:04X}'
        # Flatten composite outlines so the original glyph indices, metrics,
        # kerning and hint programs remain unchanged for other languages.
        pen = TTGlyphPen(None)
        drawing = DecomposingRecordingPen(glyphs)
        glyphs[src].draw(drawing)
        drawing.replay(pen)
        base['glyf'][name] = pen.glyph()
        base['hmtx'][name] = donor['hmtx'][src]
        additions[cp] = name
    for table in base['cmap'].tables:
        if table.isUnicode() and table.format in (4, 12):
            table.cmap.update(additions)
    for record in base['name'].names:
        value = {1:'Renaissance Book', 3:'Renaissance Book Regular 1.0',
                 4:'Renaissance Book Regular', 6:'RenaissanceBook-Regular',
                 16:'Renaissance Book'}.get(record.nameID)
        if record.nameID == 0:
            value = record.toUnicode() + ' / ArcJP Serif: Adobe, LOGOTYPE.JP. See FONT-LICENSE.txt.'
        if value:
            record.string = value.encode(record.getEncoding())
    base.save(output)
    result = TTFont(output)
    assert not points.keys() - result.getBestCmap().keys()
    print(len(additions), 'extra codepoints')


if __name__ == '__main__':
    main(*sys.argv[1:])
