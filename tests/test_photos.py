import tempfile
import unittest
from pathlib import Path

from PIL import Image

from foodbench import photos
from tests.helpers import photo


class PhotosTest(unittest.TestCase):
    def test_normalize_drops_metadata_and_numbers_the_photos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            photo(folder / "IMG_0002.jpg", gps=True)
            Image.new("RGB", (3000, 1000)).save(folder / "IMG_0001.png")
            self.assertTrue(photos.has_metadata(folder / "IMG_0002.jpg"))
            names = photos.normalize_folder(folder)
            self.assertEqual(names, ["photo-1.jpg", "photo-2.jpg"])
            self.assertEqual(sorted(p.name for p in folder.iterdir()), names)
            for name in names:
                self.assertFalse(photos.has_metadata(folder / name))
            with Image.open(folder / "photo-1.jpg") as image:
                self.assertEqual(max(image.size), photos.MAX_SIDE)
            # A second run leaves clean photos as they are.
            before = (folder / "photo-2.jpg").read_bytes()
            self.assertEqual(photos.normalize_folder(folder), names)
            self.assertEqual((folder / "photo-2.jpg").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
