import tempfile
import unittest
from pathlib import Path

from runecast import patterns
from runecast.config import AppConfig, ConfigStore, Rune, split_args


class GeometryTests(unittest.TestCase):
    def test_hex_neighbour_distance(self):
        for dq, dr in patterns.DIR_DELTAS:
            x, y = patterns.coord_to_px(dq, dr, 33.0)
            self.assertAlmostEqual((x * x + y * y) ** 0.5, 33.0 * patterns.SQRT3, places=6)

    def test_pixel_round_trip(self):
        for q in range(-7, 8):
            for r in range(-7, 8):
                x, y = patterns.coord_to_px(q, r, 41.0, 130.0, 255.0)
                self.assertEqual(patterns.px_to_coord(x, y, 41.0, 130.0, 255.0), (q, r))

    def test_snap_direction(self):
        expected = {
            0: "E",
            60: "SE",
            120: "SW",
            180: "W",
            -120: "NW",
            -60: "NE",
        }
        for degrees, name in expected.items():
            from math import cos, radians, sin
            index = patterns.snap_direction(cos(radians(degrees)), sin(radians(degrees)))
            self.assertEqual(patterns.DIR_NAMES[index], name)

    def test_opposite(self):
        for i in range(6):
            self.assertEqual(patterns.opposite(patterns.opposite(i)), i)
            self.assertEqual(patterns.opposite(i), (i + 3) % 6)


class BuilderTests(unittest.TestCase):
    def make_builder(self):
        return patterns.PatternBuilder((0, 0), 40.0, (300.0, 300.0))

    def test_first_segment(self):
        b = self.make_builder()
        self.assertTrue(b.feed(300.0 + 40.0 * patterns.SQRT3 + 2, 300.0))
        self.assertEqual(b.dirs, [patterns.DIR_NAMES.index("E")])
        self.assertEqual(b.normalized(), [[0, 0], [1, 0]])

    def test_threshold_does_not_advance(self):
        b = self.make_builder()
        self.assertFalse(b.feed(300.0 + 10, 300.0))
        self.assertEqual(b.coords, [(0, 0)])

    def test_backtrack_undoes(self):
        b = self.make_builder()
        east = 40.0 * patterns.SQRT3
        b.feed(300.0 + east, 300.0)
        self.assertEqual(len(b.dirs), 1)
        # move back to the left of the anchor -> opposite direction, undo
        b.feed(300.0 - east, 300.0)
        self.assertEqual(b.dirs, [])
        self.assertEqual(b.coords, [(0, 0)])

    def feed_coord(self, b, coord):
        x, y = patterns.coord_to_px(coord[0], coord[1], 40.0, 300.0, 300.0)
        return b.feed(x + 1.0, y + 1.0)

    def test_loop_and_no_reused_edge(self):
        b = self.make_builder()
        chain = [(1, 0), (2, -1), (2, 0), (1, 1), (0, 1), (0, 0)]
        for coord in chain:
            self.assertTrue(self.feed_coord(b, coord), coord)
        self.assertEqual(b.normalized(), [[0, 0], *map(list, chain)])
        # The loop is closed; going east would re-use the very first edge.
        self.assertFalse(self.feed_coord(b, (1, 0)))
        self.assertEqual(len(b.dirs), 6)

    def test_points_and_signature(self):
        dirs = [patterns.DIR_NAMES.index(n) for n in ("E", "NE", "SE", "SW", "W")]
        pts = patterns.points_from_dirs(dirs)
        self.assertEqual(len(pts), 6)
        rune = Rune("x", pts, "/usr/bin/true")
        self.assertEqual(rune.segments, 5)
        self.assertEqual(rune.signature(), "E NE SE SW W")


class MatchingTests(unittest.TestCase):
    def test_translation_does_not_matter(self):
        dirs = [patterns.DIR_NAMES.index(n) for n in ("E", "SE", "SW", "W")]
        a = patterns.points_from_dirs(dirs)
        b = patterns.points_from_dirs(dirs, start=(7, -3))
        self.assertTrue(patterns.points_equal(a, b))
        self.assertEqual(patterns.pattern_key(a), patterns.pattern_key(b))

    def test_orientation_matters(self):
        a = patterns.points_from_dirs([1, 2, 3])
        b = patterns.points_from_dirs([1, 2, 2])
        self.assertFalse(patterns.points_equal(a, b))

    def test_match_rune(self):
        dirs = [patterns.DIR_NAMES.index(n) for n in ("NE", "SE", "E")]
        runes = [Rune("a", patterns.points_from_dirs([1, 1]), "x"),
                 Rune("b", patterns.points_from_dirs(dirs, start=(2, 4)), "y")]
        found = patterns.match_rune(patterns.points_from_dirs(dirs), runes)
        self.assertIs(found, runes[1])
        self.assertIsNone(patterns.match_rune([[0, 0]], runes))


class ConfigTests(unittest.TestCase):
    def test_roundtrip(self):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "config.json"
        store = ConfigStore(path)
        store.load()
        pts = patterns.points_from_dirs([1, 2, 3], start=(4, 5))
        rune = Rune("Тест", pts, "/usr/bin/echo", args="hello", workdir="")
        store.add_rune(rune)
        self.assertTrue(path.exists())

        again = ConfigStore(path)
        cfg = again.load()
        self.assertEqual(len(cfg.runes), 1)
        self.assertEqual(cfg.runes[0].name, "Тест")
        self.assertEqual(cfg.runes[0].points, patterns.normalize_points(pts))
        self.assertEqual(cfg.runes[0].target, "/usr/bin/echo")

    def test_duplicate_detection(self):
        cfg = AppConfig()
        pts = patterns.points_from_dirs([1, 2])
        cfg.runes.append(Rune("a", pts, "x"))
        other = patterns.points_from_dirs([1, 2], start=(9, 9))
        self.assertIsNotNone(cfg.is_duplicate(other))
        self.assertIsNone(cfg.is_duplicate(other, exclude_id=cfg.runes[0].id))

    def test_bad_points_are_skipped(self):
        cfg = AppConfig.from_dict({"runes": [
            {"name": "bad", "points": [[0, 0]], "target": "x"},
            {"name": "good", "points": [[0, 0], [1, 0]], "target": "x"},
        ]})
        self.assertEqual([r.name for r in cfg.runes], ["good"])

    def test_split_args(self):
        self.assertEqual(split_args('--profile "my profile" --x'), ["--profile", "my profile", "--x"])
        self.assertEqual(split_args(""), [])

    def test_broken_config_is_backed_up_and_first_run(self):
        tmp = Path(tempfile.mkdtemp())
        path = tmp / "config.json"
        path.write_text("{ definitely not json", encoding="utf-8")
        store = ConfigStore(path)
        cfg = store.load()
        self.assertTrue(store.first_run)
        self.assertEqual(cfg.runes, [])
        self.assertTrue((tmp / "config.broken.json").exists())


if __name__ == "__main__":
    unittest.main()
