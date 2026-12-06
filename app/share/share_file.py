"""Paylaşım dosyası (.fstudio): seçili kayıtları başka bir Finans Studio kullanıcısına göndermek için.

İçe aktaran kişi, kayıtları "Paylaşılan: <gönderen>" olarak görür. Aynı dosya iki kez
içe aktarılırsa kayıtlar çift olmaz (her kaydın benzersiz kimliği var).
"""

import json
from datetime import datetime
from pathlib import Path

from app import VERSION
from app.data.db import TURLER, Database

FORMAT = "finans-studio-paylasim"
FORMAT_VERSION = 1


def build_share(db: Database, sender: str, tx_ids: list[int] | None = None,
                person_id: int | None = None, start: str | None = None, end: str | None = None) -> dict:
    if tx_ids is not None:
        txs = [db.get_transaction(i) for i in tx_ids]
        txs = [t for t in txs if t]
    else:
        txs = db.transactions(start, end, person_id=person_id)
    tags = {t["id"]: t["name"] for t in db.tags()}
    items = [{
        "uid": t["uid"], "date": t["date"], "description": t["description"],
        "amount_kurus": t["amount_kurus"], "kind": t["kind"],
        "tag": tags.get(t["tag_id"]), "note": t["note"],
    } for t in txs]
    moves = []
    if person_id is not None:
        for m in db.person_moves(person_id):
            if (start and m["date"] < start) or (end and m["date"] > end):
                continue
            moves.append({"uid": m["uid"], "date": m["date"], "amount_kurus": m["amount_kurus"],
                          "kind": m["kind"], "method": m["method"], "note": m["note"]})
    return {"format": FORMAT, "format_version": FORMAT_VERSION, "app_version": VERSION,
            "sender": sender, "created": datetime.now().isoformat(timespec="seconds"),
            "items": items, "moves": moves}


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
    for it in data.get("items", []):
        kind = it.get("kind") if it.get("kind") in TURLER else "harcama"
        tag_id = db.tag_id_by_name(it["tag"]) if it.get("tag") else None
        tid = db.add_transaction(it["date"], it["description"], int(it["amount_kurus"]), kind,
                                 source="paylasim", tag_id=tag_id, shared_from=sender,
                                 note=f"{sender} paylaştı" + (f" - {it['note']}" if it.get("note") else ""),
                                 uid=f"{sender}:{it['uid']}")
        if tid:
            added += 1
        else:
            dup += 1
    return added, dup
