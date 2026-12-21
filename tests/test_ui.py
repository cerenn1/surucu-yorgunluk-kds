"""HUD metin çizimi testleri (harf önbellekli hızlı çizim).  python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import ui

ITEMS = [("YORGUNLUK RİSKİ", (20, 16), ui.CYAN, 17),
         ("78.9 / 100", (20, 40), ui.RED, 32, 2),
         ("Şoför değişimi önerilir: ğüşıöç İ", (20, 120), ui.WHITE, 22)]


def pillow_reference(base, items):
    img = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    for text, (x, y), (b, g, r), size, *rest in items:
        d.text((x, y), text, font=ui._font(size), fill=(r, g, b),
               stroke_width=rest[0] if rest else 0, stroke_fill=(0, 0, 0))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


class TestDrawTexts(unittest.TestCase):
    def test_matches_pillow_rendering(self):
        base = np.full((180, 600, 3), 90, np.uint8)
        fast = ui.draw_texts(base.copy(), ITEMS)
        ref = pillow_reference(base, ITEMS)
        self.assertLess(np.abs(fast.astype(int) - ref.astype(int)).mean(), 0.5)
        self.assertGreater(np.abs(fast.astype(int) - base.astype(int)).mean(), 1.0)   # bir şey çizildi

    def test_text_partly_outside_frame_is_clipped(self):
        frame = np.zeros((50, 80, 3), np.uint8)
        ui.draw_texts(frame, [("Kenar taşması ŞĞÜ", (60, 40), ui.WHITE, 24, 2),
                              ("negatif", (-30, -10), ui.WHITE, 24)])
        self.assertEqual(frame.shape, (50, 80, 3))

    def test_empty_and_space_only_text(self):
        frame = np.zeros((40, 40, 3), np.uint8)
        ui.draw_texts(frame, [("", (5, 5), ui.WHITE, 16), ("   ", (5, 5), ui.WHITE, 16)])
        self.assertEqual(int(frame.sum()), 0)


if __name__ == "__main__":
    unittest.main()
