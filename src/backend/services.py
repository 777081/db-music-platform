"""Operacje biznesowe sklepu muzycznego."""

from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import exists, func, insert, literal, select, union, update
from werkzeug.security import generate_password_hash

from extensions import db
from models import (BibliotekaUzytkownika, PozycjaTransakcji, ProfilUzytkownika,
                    Produkt, SkladAlbumu, Transakcja, Uzytkownik, utcnow)

ROLA_UZYTKOWNIK = 1


class BladAplikacji(Exception):
    """Błąd zwracany klientowi API z podanym kodem HTTP."""

    def __init__(self, komunikat, status=400):
        super().__init__(komunikat)
        self.status = status


@contextmanager
def transakcja_db():
    """Zatwierdza wszystkie zmiany albo wycofuje je w razie błędu."""
    try:
        yield
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def sprawdz_uzytkownika(id_uzytkownika):
    uzytkownik = db.session.get(Uzytkownik, id_uzytkownika)
    if uzytkownik is None or not uzytkownik.czy_aktywny:
        raise BladAplikacji("nie ma takiego użytkownika", 404)


def zarejestruj_uzytkownika(email, nazwa, haslo, nazwa_wyswietlana):
    """Tworzy konto i profil, zwraca ID użytkownika."""
    with transakcja_db():
        zajete = select(Uzytkownik.id).where(
            (Uzytkownik.email == email) | (Uzytkownik.nazwa_uzytkownika == nazwa))
        if db.session.scalar(zajete.limit(1)):
            raise BladAplikacji("e-mail lub nazwa są zajęte", 409)
        uzytkownik = Uzytkownik(
            email=email, nazwa_uzytkownika=nazwa,
            hash_hasla=generate_password_hash(haslo), rola=ROLA_UZYTKOWNIK,
            profil=ProfilUzytkownika(nazwa_wyswietlana=nazwa_wyswietlana))
        db.session.add(uzytkownik)
    return uzytkownik.id


def dodaj_album(id_autora, tytul, cena, gatunek, okladka, utwory):
    """Tworzy album, jego utwory i skład albumu w jednej transakcji."""
    wspolne = dict(id_autora=id_autora, gatunek=gatunek, url_okladki=okladka)
    with transakcja_db():
        sprawdz_uzytkownika(id_autora)
        album = Produkt(
            typ_produktu="ALBUM", tytul=tytul, cena=cena,
            czas_trwania_sek=sum(u["czas_trwania_sek"] for u in utwory), **wspolne)
        db.session.add_all(
            SkladAlbumu(album=album, numer_utworu=nr,
                        utwor=Produkt(typ_produktu="UTWOR", **u, **wspolne))
            for nr, u in enumerate(utwory, start=1))
    return album.id


def utworz_zakup(id_uzytkownika, id_produktow):
    """Etap 1: tworzy oczekującą transakcję z pozycjami i kwotą."""
    with transakcja_db():
        sprawdz_uzytkownika(id_uzytkownika)
        posiadane = exists().where(
            BibliotekaUzytkownika.id_uzytkownika == id_uzytkownika,
            BibliotekaUzytkownika.id_produktu == Produkt.id)
        produkty = db.session.scalars(select(Produkt).where(
            Produkt.id.in_(id_produktow), Produkt.czy_aktywny, ~posiadane)).all()
        if not produkty:
            raise BladAplikacji("brak produktów do kupienia", 409)

        pozycje = [PozycjaTransakcji(produkt=p, cena=p.cena) for p in produkty]
        transakcja = Transakcja(
            id_kupujacego=id_uzytkownika, status="oczekujaca",
            kwota_calkowita=sum(p.cena for p in pozycje), pozycje=pozycje)
        db.session.add(transakcja)  # pozycje są dodawane kaskadowo
    return transakcja.id, transakcja.kwota_calkowita


def bramka_platnosci(sukces: bool) -> bool:
    """Mockup bramki płatności: zwraca przekazany wynik."""
    return sukces


def potwierdz_platnosc(id_transakcji, sukces):
    """Etap 2: po udanej płatności przyznaje produkty, zwraca status."""
    transakcja = db.session.get(Transakcja, id_transakcji)
    if transakcja is None:
        raise BladAplikacji("nie ma takiej transakcji", 404)
    if transakcja.status != "oczekujaca":
        raise BladAplikacji("transakcja nie oczekuje na płatność", 409)
    id_kupujacego = transakcja.id_kupujacego
    db.session.rollback()  # nie trzymaj transakcji DB podczas wywołania bramki

    if not bramka_platnosci(sukces):
        return "oczekujaca"  # można ponowić płatność

    with transakcja_db():
        wynik = db.session.execute(
            update(Transakcja)
            .where(Transakcja.id == id_transakcji, Transakcja.status == "oczekujaca")
            .values(status="oplacona", data_aktualizacji=utcnow()))
        if wynik.rowcount != 1:  # równoległe potwierdzenie
            raise BladAplikacji("transakcja już przetworzona", 409)

        pozycje = select(
            literal(id_kupujacego), PozycjaTransakcji.id_produktu, literal(utcnow())
        ).where(PozycjaTransakcji.id_transakcji == id_transakcji)
        db.session.execute(
            insert(BibliotekaUzytkownika)
            .from_select(["id_uzytkownika", "id_produktu", "data_nabycia"], pozycje)
            # odpowiednik ON CONFLICT DO NOTHING
            .prefix_with("IGNORE", dialect="mysql")
            .prefix_with("OR IGNORE", dialect="sqlite"))
    return "oplacona"


def zakupione_utwory(id_uzytkownika):
    """Utwory kupione osobno lub jako część albumu."""
    sprawdz_uzytkownika(id_uzytkownika)
    bezposrednie = select(BibliotekaUzytkownika.id_produktu).where(
        BibliotekaUzytkownika.id_uzytkownika == id_uzytkownika)
    z_albumow = (
        select(SkladAlbumu.id_utworu)
        .join(BibliotekaUzytkownika,
              BibliotekaUzytkownika.id_produktu == SkladAlbumu.id_albumu)
        .where(BibliotekaUzytkownika.id_uzytkownika == id_uzytkownika))
    zapytanie = (
        select(Produkt.id, Produkt.tytul, Produkt.czas_trwania_sek)
        .where(Produkt.typ_produktu == "UTWOR",
               Produkt.id.in_(union(bezposrednie, z_albumow)))
        .order_by(Produkt.tytul))
    return [dict(w) for w in db.session.execute(zapytanie).mappings()]


def ranking_albumow(gatunek):
    """10 najlepiej sprzedających się albumów; remis rozstrzyga przychód."""
    liczba = func.count().label("liczba_sprzedazy")
    przychod = func.sum(PozycjaTransakcji.cena).label("przychod")
    zapytanie = (
        select(Produkt.id, Produkt.tytul, Produkt.gatunek,
               Uzytkownik.nazwa_uzytkownika.label("autor"), liczba, przychod)
        .select_from(PozycjaTransakcji)
        .join(Transakcja, Transakcja.id == PozycjaTransakcji.id_transakcji)
        .join(Produkt, Produkt.id == PozycjaTransakcji.id_produktu)
        .join(Uzytkownik, Uzytkownik.id == Produkt.id_autora)
        .where(Produkt.typ_produktu == "ALBUM", Transakcja.status == "oplacona",
               Produkt.gatunek == gatunek, Produkt.czy_aktywny)
        .group_by(Produkt.id, Produkt.tytul, Produkt.gatunek,
                  Uzytkownik.nazwa_uzytkownika)
        .order_by(liczba.desc(), przychod.desc())
        .limit(10))
    return [dict(w) for w in db.session.execute(zapytanie).mappings()]


def aktywne_gatunki():
    """Gatunki z co najmniej 5 nowymi utworami w ostatnich 7 dniach."""
    liczba = func.count().label("liczba_nowych_utworow")
    zapytanie = (
        select(Produkt.gatunek, liczba,
               func.count(Produkt.id_autora.distinct()).label("liczba_autorow"),
               func.min(Produkt.data_utworzenia).label("pierwszy_dodany"),
               func.max(Produkt.data_utworzenia).label("ostatni_dodany"))
        .where(Produkt.czy_aktywny, Produkt.typ_produktu == "UTWOR",
               Produkt.gatunek.is_not(None),
               Produkt.data_utworzenia >= utcnow() - timedelta(days=7))
        .group_by(Produkt.gatunek)
        .having(func.count() >= 5)
        .order_by(liczba.desc()))
    return [dict(w) for w in db.session.execute(zapytanie).mappings()]