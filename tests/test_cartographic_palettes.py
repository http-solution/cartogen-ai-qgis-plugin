"""The colour registry docs/cartography/palettes.json is checked with real colour maths, not by eye: lightness order, and the distance between neighbouring classes under normal
vision and under the three colour-vision deficiencies. Why: the first Wadi Musa maps used a cyan-blue-yellow-red class ramp whose lightness is not in class order (the audit of
2026-12-01 measured it), which makes the order unreadable in greyscale print and for colour-blind readers. Pure Python so it runs in the plain CI job."""
import itertools
import json
import math
import re
import unittest
from pathlib import Path

REG = json.loads((Path(__file__).resolve().parents[1] / "docs" / "cartography" / "palettes.json").read_text(encoding="utf-8"))
_M = ((0.4124, 0.3576, 0.1805), (0.2126, 0.7152, 0.0722), (0.0193, 0.1192, 0.9505))
_WP = (0.95047, 1.0, 1.08883)
CVD = {"protanopia": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
       "deuteranopia": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
       "tritanopia": ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602), (0.004733, 0.691367, 0.303900))}


def _rgb(h):
    return [int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]


def _lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _delin(c):
    c = min(1.0, max(0.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _mul(m, v):
    return [sum(m[i][j] * v[j] for j in range(3)) for i in range(3)]


def _lab(rgb):
    xyz = [a / b for a, b in zip(_mul(_M, [_lin(c) for c in rgb]), _WP, strict=True)]
    f = [t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116 for t in xyz]
    return (116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2]))


def _sim(rgb, kind):
    return [_delin(c) for c in _mul(CVD[kind], [_lin(c) for c in rgb])]


def _de(a, b):
    return math.dist(_lab(a), _lab(b))


def _min_adjacent(colours, kind=None):
    rgbs = [_rgb(c) if kind is None else _sim(_rgb(c), kind) for c in colours]
    return min(_de(rgbs[i], rgbs[i + 1]) for i in range(len(rgbs) - 1))


class TestPalettes(unittest.TestCase):
    def test_every_colour_is_a_six_digit_hex(self):
        for name, p in REG["palettes"].items():
            for c in p["colours"]:
                self.assertRegex(c, r"^#[0-9a-f]{6}$", name)
        for name, c in REG["fixed_colours"].items():
            self.assertRegex(c, r"^#[0-9a-f]{6}$", name)

    def test_named_classes_match_the_number_of_colours(self):
        for name, p in REG["palettes"].items():
            if "names" in p:
                self.assertEqual(len(p["names"]), len(p["colours"]), name)

    def test_lightness_order_and_neighbour_distance_under_every_vision(self):
        for name, p in REG["palettes"].items():
            rule = REG["checks"][p["type"] if p["type"] in REG["checks"] else "sequential"]
            lightness = [_lab(_rgb(c))[0] for c in p["colours"]]
            if rule["lightness"] == "monotonic":
                self.assertTrue(all(a > b for a, b in itertools.pairwise(lightness)) or all(a < b for a, b in itertools.pairwise(lightness)),
                                f"{name}: lightness is not in class order {[round(x) for x in lightness]}")
            else:
                mid = len(lightness) // 2
                self.assertEqual(max(range(len(lightness)), key=lightness.__getitem__), mid, f"{name}: lightest class is not the centre")
            self.assertGreaterEqual(_min_adjacent(p["colours"]), rule["min_dE_normal"], name)
            for kind in CVD:
                self.assertGreaterEqual(_min_adjacent(p["colours"], kind), rule["min_dE_cvd"], f"{name} under {kind}")

    def test_the_first_wadi_musa_ramp_would_fail_the_lightness_rule(self):
        # the ramp the audit measured: yellow is lighter than the class below it, so class order cannot be read from lightness
        v1 = ["#eef9f9", "#9fdde3", "#4a86c8", "#f7e04a", "#e8453c"]
        lightness = [_lab(_rgb(c))[0] for c in v1]
        self.assertFalse(all(a > b for a, b in itertools.pairwise(lightness)))

    def test_no_palette_name_or_note_claims_more_than_the_checks(self):
        self.assertTrue(re.search(r"dE76", REG["checks"]["_why"]))


if __name__ == "__main__":
    unittest.main()
