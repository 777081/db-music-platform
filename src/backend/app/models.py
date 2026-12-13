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
    rola: Mapped[str] = mapped_column(String(20))

    profil: Mapped["ProfilUzytkownika"] = relationship(
        back_populates="uzytkownik", cascade="all, delete-orphan")
    albumy: Mapped[list["Album"]] = relationship(back_populates="autor")
    utwory: Mapped[list["Utwor"]] = relationship(back_populates="autor")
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


class Album(DatyMixin, AktywnyMixin, db.Model):
    """Album opublikowany przez użytkownika, z własną ceną."""

    __tablename__ = "albumy"
    __table_args__ = (CheckConstraint("cena >= 0", name="ck_albumy_cena"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    id_autora: Mapped[int] = mapped_column(ForeignKey("uzytkownicy.id"), index=True)
    tytul: Mapped[str] = mapped_column(String(200))
    cena: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    czas_trwania_sek: Mapped[int] = mapped_column(default=0)
    gatunek: Mapped[str | None] = mapped_column(String(50))
    url_okladki: Mapped[str | None] = mapped_column(String(500))

    autor: Mapped[Uzytkownik] = relationship(back_populates="albumy")
    pozycje: Mapped[list["UtworAlbumu"]] = relationship(
        back_populates="album", cascade="all, delete-orphan",
        order_by="UtworAlbumu.numer_utworu")


class Utwor(DatyMixin, AktywnyMixin, db.Model):
    """Utwór opublikowany przez użytkownika, z plikiem audio i ceną."""

    __tablename__ = "utwory"
    __table_args__ = (CheckConstraint("cena >= 0", name="ck_utwory_cena"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    id_autora: Mapped[int] = mapped_column(ForeignKey("uzytkownicy.id"), index=True)
    tytul: Mapped[str] = mapped_column(String(200))
    cena: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    url_plik_audio: Mapped[str] = mapped_column(String(500))
    czas_trwania_sek: Mapped[int]
    gatunek: Mapped[str | None] = mapped_column(String(50))
    url_okladki: Mapped[str | None] = mapped_column(String(500))

    autor: Mapped[Uzytkownik] = relationship(back_populates="utwory")
    pozycje_w_albumach: Mapped[list["UtworAlbumu"]] = relationship(
        back_populates="utwor", cascade="all, delete-orphan")


class UtworAlbumu(db.Model):
    """Przypisanie utworu do albumu wraz z numerem na liście."""

    __tablename__ = "utwory_albumu"
    __table_args__ = (
        UniqueConstraint("id_albumu", "numer_utworu", name="uq_album_numer"),
        CheckConstraint("numer_utworu > 0", name="ck_numer_utworu"),
    )

    id_albumu: Mapped[int] = mapped_column(ForeignKey("albumy.id"), primary_key=True)
    id_utworu: Mapped[int] = mapped_column(ForeignKey("utwory.id"), primary_key=True)
    numer_utworu: Mapped[int]

    album: Mapped[Album] = relationship(back_populates="pozycje")
    utwor: Mapped[Utwor] = relationship(back_populates="pozycje_w_albumach")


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
    """Pozycja transakcji z ceną z chwili zakupu.

    Wskazuje dokładnie jeden element: utwór albo album.
    """

    __tablename__ = "pozycje_transakcji"
    __table_args__ = (
        CheckConstraint(
            "(id_utworu IS NULL) <> (id_albumu IS NULL)", name="ck_pozycje_element"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    id_transakcji: Mapped[int] = mapped_column(ForeignKey("transakcje.id"), index=True)
    id_utworu: Mapped[int | None] = mapped_column(ForeignKey("utwory.id"), index=True)
    id_albumu: Mapped[int | None] = mapped_column(ForeignKey("albumy.id"), index=True)
    cena: Mapped[Decimal] = mapped_column(Numeric(10, 2))

    transakcja: Mapped[Transakcja] = relationship(back_populates="pozycje")
    utwor: Mapped["Utwor | None"] = relationship()
    album: Mapped["Album | None"] = relationship()


class BibliotekaUzytkownika(db.Model):
    """Element posiadany przez użytkownika.

    Wskazuje dokładnie jeden element: utwór albo album.
    """

    __tablename__ = "biblioteka_uzytkownika"
    __table_args__ = (
        UniqueConstraint("id_uzytkownika", "id_utworu", name="uq_biblioteka_utwor"),
        UniqueConstraint("id_uzytkownika", "id_albumu", name="uq_biblioteka_album"),
        CheckConstraint(
            "(id_utworu IS NULL) <> (id_albumu IS NULL)", name="ck_biblioteka_element"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    id_uzytkownika: Mapped[int] = mapped_column(ForeignKey("uzytkownicy.id"))
    id_utworu: Mapped[int | None] = mapped_column(ForeignKey("utwory.id"), index=True)
    id_albumu: Mapped[int | None] = mapped_column(ForeignKey("albumy.id"), index=True)
    data_nabycia: Mapped[datetime] = mapped_column(default=utcnow)

    uzytkownik: Mapped[Uzytkownik] = relationship(back_populates="biblioteka")
    utwor: Mapped["Utwor | None"] = relationship()
    album: Mapped["Album | None"] = relationship()