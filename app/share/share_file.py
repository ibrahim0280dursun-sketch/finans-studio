"""Paylaşım dosyası (.fstudio): seçili kayıtları başka bir Finans Studio kullanıcısına göndermek için.

İçe aktaran kişi, kayıtları "Paylaşılan: <gönderen>" olarak görür. Aynı dosya iki kez
içe aktarılırsa kayıtlar çift olmaz (her kaydın benzersiz kimliği var).

Kişiye gönderilen dosya onun bu ayın sonuna kadarki borcunun bütün kalemleridir (calc.person_entries). Alan tarafta harcama
kalemleri gider olarak, hepsi de gönderene borç olarak yazılır; böylece iki tarafın gördüğü borç aynıdır.
"""

import json
from datetime import date, datetime
from pathlib import Path

from app import VERSION
from app.data import calc
from app.data.db import ALDIM, IADE, ODEME, HARCAMA, TURLER, VERDIM, Database, _norm
from app.data.money import month_bounds

FORMAT = "finans-studio-paylasim"
FORMAT_VERSION = 1


def build_share(db: Database, sender: str, tx_ids: list[int] | None = None,
                person_id: int | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    son = month_bounds(today.year, today.month)[1]
    txs = [t for t in (db.get_transaction(i) for i in tx_ids or []) if t]
    tags = {t["id"]: t["name"] for t in db.tags()}
    items = [{
        "uid": t["uid"], "date": t["date"], "description": t["description"],
        "amount_kurus": t["amount_kurus"], "kind": t["kind"],
        "tag": tags.get(t["tag_id"]), "note": t["note"],
    } for t in txs]
    moves = []
    if person_id is not None:
        kayit = {t["uid"]: t for t in db.transactions()}
        for e in calc.person_entries(db):
            if e.person_id != person_id or e.date > son or not e.amount:
                continue
            ortak = {"uid": e.uid, "date": e.date, "amount_kurus": abs(e.amount)}
            if e.kind in (VERDIM, ALDIM):
                moves.append({**ortak, "kind": e.kind, "note": e.description})
            else:
                t = kayit.get(e.uid)
                items.append({**ortak, "description": e.description, "tag": t["tag_name"] if t else None, "note": t["note"] if t else None,
                              "kind": {"taksit": HARCAMA, "kredi": ODEME}.get(e.kind, e.kind)})
    return {"format": FORMAT, "format_version": FORMAT_VERSION, "app_version": VERSION,
            "sender": sender, "created": datetime.now().isoformat(timespec="seconds"),
            "borc": person_id is not None, "items": items, "moves": moves}


def write_share(data: dict, path: Path) -> Path:
    path = Path(path)
    if path.suffix != ".fstudio":
        path = path.with_suffix(".fstudio")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def read_share(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("format") != FORMAT:
        raise ValueError("Bu bir Finans Studio paylaşım dosyası değil.")
    if int(data.get("format_version", 0)) > FORMAT_VERSION:
        raise ValueError("Bu dosya daha yeni bir sürümle oluşturulmuş. Uygulamayı güncelle.")
    return data


def import_share(db: Database, data: dict) -> tuple[int, int]:
    """Döner: (eklenen, zaten var olan). Kayıtlar 'paylasim' kaynağı ve gönderen adıyla işaretlenir."""
    sender = (data.get("sender") or "Bilinmeyen").strip()
    added = dup = 0
    kisi = None
    if data.get("borc"):            # eski sürümün dosyasında yoktur: kalemler yalnızca işlem olarak eklenir
        kisi = next((p["id"] for p in db.people(include_inactive=True) if _norm(p["name"]) == _norm(sender)), None) or db.add_person(sender)

    def borc(uid, gun, tutar, artar, not_):
        """Gönderenin alacağı, benim ona borcumdur (ve tersi). Yeni yazıldıysa True."""
        once = db.conn.total_changes
        db.add_person_move(kisi, gun, tutar, ALDIM if artar else VERDIM, "diğer", not_, uid=f"{sender}:borc:{uid}")
        return db.conn.total_changes > once
    for it in data.get("items", []):
        kind = it.get("kind") if it.get("kind") in TURLER else "harcama"
        tag_id = db.tag_id_by_name(it["tag"]) if it.get("tag") else None
        tid = db.add_transaction(it["date"], it["description"], int(it["amount_kurus"]), kind,
                                 source="paylasim", tag_id=tag_id, shared_from=sender,
                                 note=f"{sender} paylaştı" + (f" - {it['note']}" if it.get("note") else ""),
                                 uid=f"{sender}:{it['uid']}")
        yeni = kisi is not None and borc(it["uid"], it["date"], int(it["amount_kurus"]), kind != IADE, it["description"])
        if tid or yeni:
            added += 1
        else:
            dup += 1
    for m in data.get("moves", []) if kisi is not None else ():
        if borc(m["uid"], m["date"], int(m["amount_kurus"]), m.get("kind") != ALDIM, m.get("note") or ""):
            added += 1
        else:
            dup += 1
    return added, dup
