"""Kredi kartları ve Krediler ekranları (kart limiti, avans hesabı, kişilere bölme)."""

from datetime import date

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QInputDialog, QSplitter
from PySide6.QtCore import Qt

from app.data import calc
from app.data.db import AVANS_KULLANIM, AVANS_ODEME, HARCAMA, IADE, PAY_ISLEM, PAY_KREDI, PAY_TAKSIT, TURLER
from app.data.money import fmt_tl, month_bounds

from . import dialogs, dialogs_kredi
from .pages import Page, button
from .widgets import (Panel, confirm, fill_table, info, label, make_table, select_id, selected_ids,
                      tr_date)


def shares_text(shares, total: int | None = None) -> str:
    """[(kişi_id, ad, kuruş)] -> 'Beyti 6.000 ₺ · Mirac 6.000 ₺ · Ben 5.500 ₺'."""
    parts = [f"{name} {fmt_tl(amt)}" for _pid, name, amt in shares if amt]
    if not parts:
        return "Ben"
    if total is not None:
        mine = total - sum(a for _p, _n, a in shares)
        if mine > 0:
            parts.append(f"Ben {fmt_tl(mine)}")
    return " · ".join(parts)


def pick_person(parent, db) -> int | None | bool:
    """Kişi seçtirir. Vazgeçilirse False, 'Ben' seçilirse None döner."""
    people = db.people()
    if not people:
        info(parent, "Önce Kişiler sekmesinden kişi ekle.")
        return False
    names = ["Ben (kimseye atanmasın)"] + [p["name"] for p in people]
    name, ok = QInputDialog.getItem(parent, "Kişiye ata", "Kimin?", names, 0, False)
    if not ok:
        return False
    return None if name == names[0] else next(p["id"] for p in people if p["name"] == name)


# ------------------------------------------------------------------ Kredi kartları
class CardsPage(Page):
    RANGES = ["Seçili ay", "Son ekstreden beri", "Tümü"]

    def __init__(self, db):
        super().__init__(db, "Kredi kartları")
        bar = QHBoxLayout()
        bar.addWidget(button("+ Kart", self._add_card, primary=True))
        bar.addWidget(button("Kartı düzenle / limit gir", self._edit_card))
        bar.addStretch()
        self.lay.addLayout(bar)
        self.cards = make_table(["Kart", "Ad", "Limit", "Kullanılan", "Kullanılabilir", "Bankanın son bilgisi",
                                 "Son ekstre borcu", "Son ödeme"], stretch_col=1)
        self.cards.setMinimumHeight(110)
        self.cards.setMaximumHeight(220)
        self.cards.itemSelectionChanged.connect(self._show_card)
        self.cards.doubleClicked.connect(self._edit_card)
        self.lay.addWidget(self.cards)
        self.limit_note = label("", "muted", wrap=True)
        self.lay.addWidget(self.limit_note)

        tx_panel = Panel()
        head = QHBoxLayout()
        self.tx_title = label("İşlemler", "sectionTitle")
        head.addWidget(self.tx_title)
        head.addStretch()
        self.range = QComboBox()
        self.range.addItems(self.RANGES)
        self.range.currentIndexChanged.connect(lambda _i: self._show_card())
        head.addWidget(self.range)
        tx_panel.lay.addLayout(head)
        acts = QHBoxLayout()
        acts.addWidget(button("Kişiye ata", self._assign_tx))
        acts.addWidget(button("Kişilere böl", self._split_tx, primary=True))
        acts.addWidget(button("Bana al", self._mine_tx))
        acts.addStretch()
        self.tx_total = label("", "muted")
        acts.addWidget(self.tx_total)
        tx_panel.lay.addLayout(acts)
        self.txs = make_table(["Tarih", "Açıklama", "Tür", "Tutar", "Kimin", "Etiket"], stretch_col=1)
        self.txs.setMinimumHeight(280)
        self.txs.doubleClicked.connect(self._split_tx)
        tx_panel.lay.addWidget(self.txs)
        self.lay.addWidget(tx_panel)

        pl_panel = Panel("Bu karttaki taksitler")
        pacts = QHBoxLayout()
        pacts.addWidget(button("Kişiye ata", self._assign_plan))
        pacts.addWidget(button("Kişilere böl (aylık)", self._split_plan, primary=True))
        pacts.addWidget(button("Bana al", self._mine_plan))
        pacts.addStretch()
        pl_panel.lay.addLayout(pacts)
        self.plans = make_table(["Açıklama", "Toplam", "Aylık", "Ödenen", "Kalan", "Bitiş", "Kimin (aylık)"],
                                stretch_col=0)
        self.plans.setMinimumHeight(200)
        self.plans.doubleClicked.connect(self._split_plan)
        pl_panel.lay.addWidget(self.plans)
        self.lay.addWidget(pl_panel)
        self.lay.addStretch()

    # ---- kartlar
    def _card_no(self):
        ids = selected_ids(self.cards)
        return ids[0] if ids else None

    def _add_card(self):
        if dialogs_kredi.CardDialog(self.db, parent=self).exec():
            self._changed()

    def _edit_card(self, *_):
        no = self._card_no()
        if no is None:
            return
        if dialogs_kredi.CardDialog(self.db, self.db.card(no), parent=self).exec():
            self._changed()

    def refresh(self):
        cur = self._card_no()
        self.statuses = {c.card: c for c in calc.card_statuses(self.db)}
        rows, ids = [], []
        for c in self.statuses.values():
            known = (f"{tr_date(c.anchor_date)} ({c.anchor_source})" if c.anchor_date else "yok")
            rows.append([f"**** {c.card}", c.name or ("Paracard" if c.card_type == "paracard" else ""),
                         c.limit if c.limit is not None else "", c.used if c.used is not None else "",
                         c.available if c.available is not None else "", known,
                         c.statement_total if c.statement_total is not None else "", tr_date(c.due_date)])
            ids.append(c.card)
        fill_table(self.cards, rows, ids=ids, money_cols=(2, 3, 4, 6))
        select_id(self.cards, cur)  # tablo sıralanmış olabilir: kimliğe göre seç
        self._show_card()

    def _show_card(self):
        no = self._card_no()
        if no is None:
            self.tx_title.setText("İşlemler")
            self.limit_note.setText("Henüz kart yok. Ekstre mailleri gelince kartlar kendiliğinden eklenir; "
                                    "'+ Kart' ile elle de ekleyebilirsin.")
            fill_table(self.txs, [])
            fill_table(self.plans, [])
            return
        c = self.statuses.get(no)
        self.tx_title.setText(f"**** {no} işlemleri")
        if c and c.available is not None:
            self.limit_note.setText(
                f"**** {no}: bankanın {tr_date(c.anchor_date)} tarihli bilgisine göre kullanılabilir limit "
                f"{fmt_tl(c.available + c.since_spent - c.since_freed)}; sonrasında {fmt_tl(c.since_spent)} "
                f"harcama/taksitli alışveriş düşüldü, {fmt_tl(c.since_freed)} iade/ödeme eklendi → "
                f"tahmini kalan {fmt_tl(c.available)}. Bankadakiyle aynı değilse 'Kartı düzenle'den güncel "
                "kullanılabilir limiti yaz.")
        else:
            self.limit_note.setText(f"**** {no} için limit bilgisi yok. 'Kartı düzenle / limit gir' ile kart "
                                    "limitini ve bankada gördüğün kullanılabilir limiti yaz; ekstre gelince de "
                                    "kendiliğinden dolar.")
        rng = self.range.currentIndex()
        start = end = None
        if rng == 0:
            start, end = month_bounds(self.year, self.month)
        elif rng == 1:
            st = next((s for s in self.db.statements(card_type=None) if s["card"] == no), None)
            start = st["cut_date"] if st else None
        txs = [t for t in self.db.transactions(start, end) if t["card"] == no and
               not (start and rng == 1 and t["date"] <= start)]
        splits = self.db.all_splits(PAY_ISLEM)
        rows, total = [], 0
        for t in txs:
            sh = calc.tx_share_amounts(t, splits.get(t["id"]))
            rows.append([tr_date(t["date"]), t["description"], TURLER.get(t["kind"], t["kind"]), t["amount_kurus"],
                         shares_text(sh, t["amount_kurus"]), t["tag_name"] or ""])
            if t["kind"] == HARCAMA:
                total += t["amount_kurus"]
            elif t["kind"] == IADE:
                total -= t["amount_kurus"]
        # Seçili aya düşen taksitler de harcamadır; kimliksiz satır (bölme/atama alttaki taksit tablosundan).
        dues = [d for d in calc.dues_in_month(self.db, self.year, self.month)
                if d.kind == "taksit" and d.card == no] if rng == 0 else []
        for d in dues:
            rows.append([tr_date(d.due.isoformat()), d.description, f"Taksit {d.no}/{d.count}", d.amount,
                         shares_text(d.shares, d.amount), d.tag_name or ""])
            total += d.amount
        ids = [t["id"] for t in txs] + [None] * len(dues)
        dates = [t["date"] for t in txs] + [d.due.isoformat() for d in dues]
        order = sorted(range(len(rows)), key=dates.__getitem__, reverse=True)   # tarihe göre iç içe
        fill_table(self.txs, [rows[i] for i in order], ids=[ids[i] for i in order], money_cols=(3,))
        self.tx_total.setText(f"{len(rows)} kayıt · harcama toplamı {fmt_tl(total)}"
                              + (f" ({len(dues)} taksit dahil)" if dues else ""))

        psplits = self.db.all_splits(PAY_TAKSIT)
        statuses = {d.ref_id: d for d in calc.debt_statuses(self.db) if d.kind == "taksit"}
        prow, pids = [], []
        for pl in self.db.plans():
            if pl["card"] != no:
                continue
            d = statuses.get(pl["id"])
            sh = calc.plan_share_amounts(pl, psplits.get(pl["id"]), 0)
            prow.append([pl["description"], pl["total_kurus"], pl["monthly_kurus"],
                         f"{d.paid_count}/{d.count}" if d else "", d.remaining_amount if d else 0,
                         d.end_date.strftime("%d.%m.%Y") if d else "", shares_text(sh, pl["monthly_kurus"])])
            pids.append(pl["id"])
        fill_table(self.plans, prow, ids=pids, money_cols=(1, 2, 4))

    # ---- işlemler
    def _tx_ids(self):
        return selected_ids(self.txs)

    def _assign_tx(self):
        ids = self._tx_ids()
        if not ids:
            return
        pid = pick_person(self, self.db)
        if pid is False:
            return
        for i in ids:
            self.db.clear_splits(PAY_ISLEM, i)
            self.db.update_transaction(i, person_id=pid)
        self._changed()

    def _mine_tx(self):
        ids = self._tx_ids()
        for i in ids:
            self.db.clear_splits(PAY_ISLEM, i)
            self.db.update_transaction(i, person_id=None)
        if ids:
            self._changed()

    def _split_tx(self, *_):
        ids = self._tx_ids()
        if len(ids) != 1:
            if ids:
                info(self, "Bölmek için tek bir işlem seç.")
            return
        if not self.db.people():
            info(self, "Önce Kişiler sekmesinden kişi ekle.")
            return
        t = self.db.get_transaction(ids[0])
        if dialogs_kredi.SplitDialog(self.db, PAY_ISLEM, t["id"], t["amount_kurus"],
                                     f"{tr_date(t['date'])} {t['description']}", parent=self).exec():
            self._changed()

    # ---- taksitler
    def _plan_ids(self):
        return selected_ids(self.plans)

    def _assign_plan(self):
        ids = self._plan_ids()
        if not ids:
            return
        pid = pick_person(self, self.db)
        if pid is False:
            return
        for i in ids:
            self.db.clear_splits(PAY_TAKSIT, i)
            self.db.conn.execute("UPDATE installment_plans SET person_id=? WHERE id=?", (pid, i))
        self.db.conn.commit()
        self._changed()

    def _mine_plan(self):
        ids = self._plan_ids()
        for i in ids:
            self.db.clear_splits(PAY_TAKSIT, i)
            self.db.conn.execute("UPDATE installment_plans SET person_id=NULL WHERE id=?", (i,))
        self.db.conn.commit()
        if ids:
            self._changed()

    def _split_plan(self, *_):
        ids = self._plan_ids()
        if len(ids) != 1:
            return
        if not self.db.people():
            info(self, "Önce Kişiler sekmesinden kişi ekle.")
            return
        pl = next(p for p in self.db.plans() if p["id"] == ids[0])
        if dialogs_kredi.SplitDialog(self.db, PAY_TAKSIT, pl["id"], pl["monthly_kurus"],
                                     f"{pl['description']} ({pl['count']} taksit)", per_month=True,
                                     parent=self).exec():
            self._changed()


# ------------------------------------------------------------------ Krediler
class LoansPage(Page):
    def __init__(self, db):
        super().__init__(db, "Krediler")
        bar = QHBoxLayout()
        bar.addWidget(button("+ Kredi", self._add, primary=True))
        bar.addWidget(button("Düzenle", self._edit))
        bar.addWidget(button("Kişilere böl", self._split))
        bar.addWidget(button("Sil", self._delete))
        bar.addStretch()
        self.lay.addLayout(bar)
        self.table = make_table(["Banka", "Açıklama", "Çekilen", "Aylık", "Ödenen", "Kalan borç", "Sonraki",
                                 "Bitiş", "Kimin (aylık)"], stretch_col=1)
        self.table.setMinimumHeight(130)
        self.table.setMaximumHeight(260)
        self.table.itemSelectionChanged.connect(self._show)
        self.table.doubleClicked.connect(self._edit)
        self.lay.addWidget(self.table)
        self.totals = label("", "muted", wrap=True)
        self.lay.addWidget(self.totals)

        sched = Panel("Ödeme planı")
        self.sched_title = label("", "muted")
        sched.lay.addWidget(self.sched_title)
        self.sched = make_table(["No", "Tarih", "Tutar", "Durum", "Kimin"], stretch_col=4)
        self.sched.setMinimumHeight(240)
        sched.lay.addWidget(self.sched)
        self.lay.addWidget(sched)

        adv = Panel("Açık avans hesabı")
        aacts = QHBoxLayout()
        aacts.addWidget(button("+ Avans hesabı", self._adv_add, primary=True))
        aacts.addWidget(button("Düzenle", self._adv_edit))
        aacts.addWidget(button("+ Kullandım", lambda: self._adv_move(AVANS_KULLANIM)))
        aacts.addWidget(button("+ Ödedim", lambda: self._adv_move(AVANS_ODEME)))
        aacts.addWidget(button("Hareketi sil", self._adv_del_move))
        aacts.addWidget(button("Hesabı sil", self._adv_delete))
        aacts.addStretch()
        adv.lay.addLayout(aacts)
        split = QSplitter(Qt.Horizontal)
        self.advs = make_table(["Ad", "Banka", "Limit", "Borç", "Kalan", "Tahmini aylık faiz"], stretch_col=0)
        self.advs.setMinimumHeight(160)
        self.advs.itemSelectionChanged.connect(self._adv_show)
        split.addWidget(self.advs)
        self.adv_moves = make_table(["Tarih", "Tür", "Tutar", "Not"], stretch_col=3)
        split.addWidget(self.adv_moves)
        split.setSizes([560, 420])
        adv.lay.addWidget(split)
        self.lay.addWidget(adv)
        self.lay.addStretch()

    def _sel(self):
        ids = selected_ids(self.table)
        return ids[0] if ids else None

    def _loan(self, loan_id):
        return next((ln for ln in self.db.loans() if ln["id"] == loan_id), None)

    def refresh(self):
        cur = self._sel()
        today = date.today()
        statuses = {d.ref_id: d for d in calc.debt_statuses(self.db, today) if d.kind == "kredi"}
        splits = self.db.all_splits(PAY_KREDI)
        rows, ids = [], []
        total_left = monthly = 0
        for ln in self.db.loans():
            d = statuses[ln["id"]]
            sh = calc.loan_share_amounts(ln, splits.get(ln["id"]))
            rows.append([ln["bank"], ln["description"], ln["principal_kurus"] or "", ln["monthly_kurus"],
                         f"{d.paid_count}/{d.count}", d.remaining_amount,
                         d.next_due.strftime("%d.%m.%Y") if d.next_due else "bitti", d.end_date.strftime("%d.%m.%Y"),
                         shares_text(sh, ln["monthly_kurus"])])
            ids.append(ln["id"])
            total_left += d.remaining_amount
            if d.next_due:
                monthly += ln["monthly_kurus"]
        fill_table(self.table, rows, ids=ids, money_cols=(2, 3, 5))
        self.totals.setText(f"Toplam kalan kredi borcu {fmt_tl(total_left)} · aylık {fmt_tl(monthly)}"
                            if ids else "Henüz kredi yok. '+ Kredi' ile ekle.")
        if ids:
            select_id(self.table, cur)
        self._show()
        self._adv_refresh()

    def _show(self):
        ln = self._loan(self._sel()) if self._sel() else None
        if not ln:
            self.sched_title.setText("")
            fill_table(self.sched, [])
            return
        rows = calc.loan_schedule(self.db, ln)
        paid = sum(r.amount for r in rows if r.paid)
        left = sum(r.amount for r in rows if not r.paid)
        self.sched_title.setText(f"{ln['bank']} - {ln['description']}: ödenen {fmt_tl(paid)}, kalan {fmt_tl(left)}")
        fill_table(self.sched, [[r.no, r.due.strftime("%d.%m.%Y"), r.amount, "ödendi" if r.paid else "bekliyor",
                                 shares_text(r.shares, r.amount)] for r in rows], money_cols=(2,))

    def _add(self):
        if dialogs.LoanDialog(self.db, parent=self).exec():
            self._changed()

    def _edit(self, *_):
        ln = self._loan(self._sel()) if self._sel() else None
        if ln and dialogs.LoanDialog(self.db, ln, parent=self).exec():
            self._changed()

    def _split(self):
        ln = self._loan(self._sel()) if self._sel() else None
        if not ln:
            return
        if not self.db.people():
            info(self, "Önce Kişiler sekmesinden kişi ekle.")
            return
        if dialogs_kredi.SplitDialog(self.db, PAY_KREDI, ln["id"], ln["monthly_kurus"],
                                     f"{ln['bank']} - {ln['description']}", per_month=True, parent=self).exec():
            self._changed()

    def _delete(self):
        sel = self._sel()
        if sel and confirm(self, "Seçili kredi silinsin mi?"):
            self.db.delete_loan(sel)
            self._changed()

    # ---- avans
    def _adv_sel(self):
        ids = selected_ids(self.advs)
        return ids[0] if ids else None

    def _adv_refresh(self):
        cur = self._adv_sel()
        sts = calc.advance_statuses(self.db)
        fill_table(self.advs, [[a.name, a.bank, a.limit, a.debt, a.remaining,
                                a.est_interest if a.est_interest is not None else ""] for a in sts],
                   ids=[a.acc_id for a in sts], money_cols=(2, 3, 4, 5))
        ids = [a.acc_id for a in sts]
        if ids:
            select_id(self.advs, cur)
        self._adv_show()

    def _adv_show(self):
        acc = self._adv_sel()
        if acc is None:
            fill_table(self.adv_moves, [])
            return
        mv = self.db.advance_moves(acc)
        fill_table(self.adv_moves, [[tr_date(m["date"]), "Kullandım" if m["kind"] == AVANS_KULLANIM else "Ödedim",
                                     m["amount_kurus"], m["note"] or ""] for m in mv],
                   ids=[m["id"] for m in mv], money_cols=(2,))

    def _adv_add(self):
        if dialogs_kredi.AdvanceDialog(self.db, parent=self).exec():
            self._changed()

    def _adv_edit(self):
        acc = self._adv_sel()
        row = next((a for a in self.db.advances() if a["id"] == acc), None)
        if row and dialogs_kredi.AdvanceDialog(self.db, row, parent=self).exec():
            self._changed()

    def _adv_move(self, kind):
        acc = self._adv_sel()
        if acc is None:
            info(self, "Önce '+ Avans hesabı' ile hesabını tanımla.")
            return
        if dialogs_kredi.AdvanceMoveDialog(self.db, acc, kind, parent=self).exec():
            self._changed()

    def _adv_del_move(self):
        ids = selected_ids(self.adv_moves)
        if ids and confirm(self, "Seçili hareket silinsin mi?"):
            for i in ids:
                self.db.delete_advance_move(i)
            self._changed()

    def _adv_delete(self):
        acc = self._adv_sel()
        if acc and confirm(self, "Avans hesabı ve hareketleri silinsin mi?"):
            self.db.delete_advance(acc)
            self._changed()
