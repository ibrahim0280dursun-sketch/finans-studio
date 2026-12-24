"""Birden çok test dosyasının kullandığı örnek mailler ve kayıtlar."""
from datetime import date
from pathlib import Path

from app.kopru import Kopru
from app.mail.imap_client import RawMail

SAMPLE_HTML = """<html><body><p>Sayın IBRAHIM DURSUN,</p>
<p>**** **** **** 1234 numaralı kartınızla 05.12.2026 tarihinde MIGROS KADIKOY işyerinde
1.250,75 TL tutarında harcama yapılmıştır.</p></body></html>"""

ANLIK = ("Değerli Müşterimiz, 5549********1111 numaralı kartınız ile 06.12.2026 tarihinde MIGROS KADIKOY "
         "işyerinde 1.250,50 TL tutarında harcama yapılmıştır. Kartınızın kullanılabilir limiti 20.000,00 TL'dir.")

SAMPLE = (Path(__file__).parent / "fixtures" / "mails" / "ekstre_ornek.txt").read_text(encoding="utf-8")

TRANSFER_HTML = """<td>Giden PT Bilgilendirmesi<h2>Havale</h2> Değerli Müşterimiz, <b>Para transferi işleminiz
gerçekleşmiştir.</b><br><b>Gönderen Bilgileri: </b>ÖR***** Kİ**** MASLAK - 342 ****327<br>
<b>Alıcı Bilgileri: </b>SE** TÜ**** YAKACIK - 1230 TR79000***179<br>Tutar: 2.000,00 TL<br>
İşlem Tarihi: 04.12.2026 16:47<br>Açıklama: borç<br>Garanti BBVA</td>"""


def ornek(db):
    """Paylaşılan kart, taksit, kredi ve para hareketi olan örnek ay; dönen: kişinin kimliği."""
    a = db.add_person("Ayşe")
    db.upsert_card("1234")
    db.add_transaction("2026-12-08", "MARKET", 10000, card="1234")
    db.add_transaction("2026-12-08", "BENZIN", 6000, card="1234", person_id=a)
    db.add_transaction("2026-12-09", "IADE", 1000, kind="iade", card="1234")
    db.add_transaction("2026-12-09", "Havale → AYŞE ÖRNEK", 5000, kind="odeme", person_id=a)
    db.add_plan("TELEFON", 60000, 6, "2026-12-12", card="1234", person_id=a)
    db.set_splits("kredi", db.add_loan("İhtiyaç", 20000, 12, "2026-12-20"), {a: 8000})
    db.add_person_move(a, "2026-12-10", 2000, "aldim")
    return a


def nakit(db):
    return {s[0]: s[1] for s in Kopru(db)._nakit()}


def hareket(no, gun, ad, etiket, tutar):
    """Bankanın hesap hareketi maili."""
    g = ".".join(reversed(gun.split("-")))
    return RawMail(f"m{no}", "garanti@info.garantibbva.com.tr", "Hesap hareketleriniz", date(2026, 12, 21),
                   f"Hesap Numarası: 111 - ****4321\n{g}\n{ad}\n{etiket}\n{tutar}\n5.000,00\n{gun}-10.00.01.00000{no}\n")
