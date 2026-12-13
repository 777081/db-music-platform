"""Modele bazy danych sklepu muzycznego."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from extensions import db


def utcnow():
    """Zwraca bieżący czas UTC bez informacji o strefie."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DatyMixin:
    """Mixin daty utworzenia i ostatniej aktualizacji (UTC)."""

    data_utworzenia: Mapped[datetime] = mapped_column(default=utcnow)
    data_aktualizacji: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class AktywnyMixin:
    """Mixin flagi ``czy_aktywny``."""

    czy_aktywny: Mapped[bool] = mapped_column(default=True)


class Uzytkownik(DatyMixin, AktywnyMixin, db.Model):
    """Konto użytkownika, który może publikować i kupować muzykę.

    Hasło jest przechowywane wyłącznie jako hash.
    """

    __tablename__ = "uzytkownicy"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    nazwa_uzytkownika: Mapped[str] = mapped_column(String(50), unique=True)
    hash_hasla: Mapped[str] = mapped_column(String(255))
    rola: Mapped[int]

    profil: Mapped["ProfilUzytkownika"] = relationship(
        back_populates="uzytkownik", cascade="all, delete-orphan")
    produkty: Mapped[list["Produkt"]] = relationship(back_populates="autor")
    transakcje: Mapped[list["Transakcja"]] = relationship(back_populates="kupujacy")
    biblioteka: Mapped[list["BibliotekaUzytkownika"]] = relationship(
        back_populates="uzytkownik", cascade="all, delete-orphan")


class ProfilUzytkownika(DatyMixin, db.Model):
    """Publiczny profil, najwyżej jeden na użytkownika."""

    __tablename__ = "profile_uzytkownikow"

    id_uzytkownika: Mapped[int] = mapped_column(
        ForeignKey("uzytkownicy.id"), primary_key=True)
    nazwa_wyswietlana: Mapped[str] = mapped_column(String(100))
    opis: Mapped[str | None] = mapped_column(Text)
    url_zdjecia_profilowego: Mapped[str | None] = mapped_column(String(500))

    uzytkownik: Mapped[Uzytkownik] = relationship(back_populates="profil")


class Produkt(DatyMixin, AktywnyMixin, db.Model):
    """Album albo utwór, rozróżniane przez ``typ_produktu``."""

    __tablename__ = "produkty"
    __table_args__ = (
        CheckConstraint("typ_produktu IN ('ALBUM', 'UTWOR')", name="ck_produkty_typ"),
        CheckConstraint("cena >= 0", name="ck_produkty_cena"),
        CheckConstraint(
            "typ_produktu <> 'UTWOR' OR url_plik_audio IS NOT NULL",
            name="ck_produkty_audio",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    id_autora: Mapped[int] = mapped_column(ForeignKey("uzytkownicy.id"), index=True)
    typ_produktu: Mapped[str] = mapped_column(String(5))
    tytul: Mapped[str] = mapped_column(String(200))
    cena: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    url_plik_audio: Mapped[str | None] = mapped_column(String(500))
    czas_trwania_sek: Mapped[int]
    gatunek: Mapped[str | None] = mapped_column(String(50))
    url_okladki: Mapped[str | None] = mapped_column(String(500))

    autor: Mapped[Uzytkownik] = relationship(back_populates="produkty")


class SkladAlbumu(db.Model):
    """Przypisanie utworu do albumu wraz z numerem na liście."""

    __tablename__ = "sklad_albumu"
    __table_args__ = (
        UniqueConstraint("id_albumu", "numer_utworu", name="uq_album_numer"),
        CheckConstraint("numer_utworu > 0", name="ck_numer_utworu"),
    )

    id_albumu: Mapped[int] = mapped_column(ForeignKey("produkty.id"), primary_key=True)
    id_utworu: Mapped[int] = mapped_column(ForeignKey("produkty.id"), primary_key=True)
    numer_utworu: Mapped[int]

    album: Mapped[Produkt] = relationship(foreign_keys=[id_albumu])
    utwor: Mapped[Produkt] = relationship(foreign_keys=[id_utworu])


class Transakcja(DatyMixin, AktywnyMixin, db.Model):
    """Zakup dokonany przez użytkownika, złożony z pozycji."""

    __tablename__ = "transakcje"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_kupujacego: Mapped[int] = mapped_column(ForeignKey("uzytkownicy.id"), index=True)
    kwota_calkowita: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(String(20))

    kupujacy: Mapped[Uzytkownik] = relationship(back_populates="transakcje")
    pozycje: Mapped[list["PozycjaTransakcji"]] = relationship(
        back_populates="transakcja", cascade="all, delete-orphan")


class PozycjaTransakcji(db.Model):
    """Produkt w transakcji z ceną z chwili zakupu."""

    __tablename__ = "pozycje_transakcji"
    __table_args__ = (
        UniqueConstraint("id_transakcji", "id_produktu", name="uq_transakcja_produkt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    id_transakcji: Mapped[int] = mapped_column(ForeignKey("transakcje.id"))
    id_produktu: Mapped[int] = mapped_column(ForeignKey("produkty.id"), index=True)
    cena: Mapped[Decimal] = mapped_column(Numeric(10, 2))

    transakcja: Mapped[Transakcja] = relationship(back_populates="pozycje")
    produkt: Mapped[Produkt] = relationship()


class BibliotekaUzytkownika(db.Model):
    """Produkt posiadany przez użytkownika."""

    __tablename__ = "biblioteka_uzytkownika"

    id_uzytkownika: Mapped[int] = mapped_column(
        ForeignKey("uzytkownicy.id"), primary_key=True)
    id_produktu: Mapped[int] = mapped_column(
        ForeignKey("produkty.id"), primary_key=True)
    data_nabycia: Mapped[datetime] = mapped_column(default=utcnow)

    uzytkownik: Mapped[Uzytkownik] = relationship(back_populates="biblioteka")
    produkt: Mapped[Produkt] = relationship()