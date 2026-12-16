import sqlite3
import unittest
from io import BytesIO
from unittest.mock import Mock
from zipfile import ZipFile
from tools.x65_catalogue import Catalogue, breakdown, fold, translate, import_index


class CatalogueTests(unittest.TestCase):
    def index(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
        create table profiles(digest,label);
        create table addresses(profile,address);
        create table parameters(profile,name,layout);
        create table faults(profile,name,code,domain);
        insert into profiles values ('a','5NR'),('b','AB82E');
        insert into addresses values ('a','7A'),('b','2C');
        insert into parameters values ('a','Régime moteur','{}');
        insert into faults values ('b','Réseau CAN','36944','DDT');
        """)
        return Mock(connect=lambda: db)

    def test_pl_fr(self):
        data = Catalogue(self.index(), "parameters")
        self.assertEqual(data.search("7A", "obroty"), data.search(None, "regime moteur"))
        self.assertEqual(data.search(None, "5nr obroty")[0][0], "Obroty silnika")
        self.assertFalse(data.search("2C", "obroty"))

    def test_dtc(self):
        data = Catalogue(self.index(), "faults")
        self.assertEqual(data.search("2C", "9050"), data.search(None, "36944"))
        self.assertIn("Sieć CAN", data.search(None, "0x9050")[0][0])

    def test_counts(self):
        self.assertEqual(breakdown(self.index()), {"7A": [1,1,0], "2C":[1,0,1]})

    def test_original(self):
        self.assertEqual(translate("ABC-93"), "ABC-93")
        self.assertEqual(fold("Prędkość kół"), "predkosc kol")

    def test_archive(self):
        index = Mock()
        raw = b"\x1f\x8bpayload"
        for name in ("X65.sqlite.gz", "other.txt"):
            stream = BytesIO()
            with ZipFile(stream, "w") as archive:
                archive.writestr(name, raw)
            if name.endswith(".gz"):
                import_index(index, stream.getvalue())
                self.assertEqual(index.install.call_args.args[0].read(), raw)
            else:
                with self.assertRaises(ValueError):
                    import_index(index, stream.getvalue())
        index.install.assert_called_once()
