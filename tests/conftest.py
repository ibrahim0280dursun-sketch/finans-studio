"""Bütün testlerin ortak hazırlığı. Hangi konunun hangi dosyada olduğu CLAUDE.md'deki test haritasında."""
import pytest

from app import kopru, paths
from app.data import kasa
from app.data.db import Database


@pytest.fixture(autouse=True)
def ortam(tmp_path, monkeypatch):
    """Hiçbir test gerçek tema klasörüne, veri klasörüne ya da Belgeler'e dokunmasın."""
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "temalar"))
    monkeypatch.setenv("FINANS_STUDIO_HOME", str(tmp_path / "veri"))
    monkeypatch.setattr(paths, "export_dir", lambda: tmp_path)
    monkeypatch.setattr(kasa, "_N", 2)          # parola türetme bilerek yavaştır; gerçek değer: test_bozuk_kasa...


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


@pytest.fixture
def k(db):
    """Örnek kayıtlı köprü: iki kişi, bir kart, bir harcama, bir taksit, bir kredi."""
    db.add_person("Deniz")
    db.add_person("Tuğçe")
    db.upsert_card("1234")
    db.add_transaction("2026-12-08", "MIGROS", 125050, card="1234")
    db.add_plan("TELEFON", 5400000, 9, "2026-12-08", card="1234")
    db.add_loan("İhtiyaç", 1750000, 24, "2026-12-08", 30000000)
    return kopru.Kopru(db)
