from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from extensions import db
from models import (
    BibliotekaUzytkownika,
    PozycjaTransakcji,
    Produkt,
    SkladAlbumu,
    Transakcja,
    Uzytkownik,
    utcnow,
)


def _dane_albumu(id_autora, **zmiany):
    dane = {
        "id_autora": id_autora,
        "tytul": "Album testowy",
        "cena": "9.99",
        "gatunek": "Rock",
        "url_okladki": "https://example.com/okladka.jpg",
        "utwory": [
            {
                "tytul": "Utwór pierwszy",
                "cena": "1.25",
                "url_plik_audio": "https://example.com/pierwszy.mp3",
                "czas_trwania_sek": 180,
            },
            {
                "tytul": "Utwór drugi",
                "cena": "1.50",
                "url_plik_audio": "https://example.com/drugi.mp3",
                "czas_trwania_sek": 210,
            },
        ],
    }
    dane.update(zmiany)
    return dane


def _opublikuj_album(client, id_autora, **zmiany):
    response = client.post(
        "/api/albumy", json=_dane_albumu(id_autora, **zmiany))
    assert response.status_code == 201
    return response.get_json()["id"]


def test_rejestracja_zapisuje_uzytkownika(id_uzytkownika):
    uzytkownik = db.session.get(Uzytkownik, id_uzytkownika)

    assert uzytkownik.email == "jan@example.com"
    assert uzytkownik.hash_hasla != "haslo1234"
    assert uzytkownik.profil.nazwa_wyswietlana == "Jan"


def test_nowy_uzytkownik_ma_pusta_biblioteke(client, id_uzytkownika):
    response = client.get(f"/api/uzytkownicy/{id_uzytkownika}/utwory")

    assert response.status_code == 200
    assert response.get_json() == []


@pytest.mark.parametrize(
    "zmiany",
    [
        {"email": ""},
        {"email": "x" * 256},
        {"nazwa": ""},
        {"nazwa": "x" * 51},
        {"haslo": "1234567"},
        {"haslo": "x" * 129},
        {"haslo": None},
        {"nazwa_wyswietlana": ""},
        {"nazwa_wyswietlana": "x" * 101},
    ],
)
def test_rejestracja_odrzuca_brakujace_lub_nieprawidlowe_pola(
        client, zmiany):
    dane = {
        "email": "nowy@example.com",
        "nazwa": "nowy",
        "haslo": "haslo1234",
        "nazwa_wyswietlana": "Nowy",
    }
    dane.update(zmiany)

    response = client.post("/api/uzytkownicy", json=dane)

    assert response.status_code == 400


@pytest.mark.parametrize(
    "email,nazwa",
    [
        ("jan@example.com", "inna_nazwa"),
        ("inny@example.com", "jan"),
    ],
)
def test_rejestracja_odrzuca_zajety_email_lub_nazwe(
        client, id_uzytkownika, email, nazwa):
    response = client.post("/api/uzytkownicy", json={
        "email": email,
        "nazwa": nazwa,
        "haslo": "haslo1234",
        "nazwa_wyswietlana": "Inny",
    })

    assert response.status_code == 409
    assert db.session.scalar(select(db.func.count()).select_from(Uzytkownik)) == 1


@pytest.mark.parametrize(
    "zmiany",
    [
        {"tytul": ""},
        {"cena": "-0.01"},
        {"cena": "nie-kwota"},
        {"gatunek": ""},
        {"url_okladki": ""},
        {"utwory": []},
        {"utwory": ["nie-obiekt"]},
        {"utwory": [{"tytul": "", "cena": "1", "url_plik_audio": "audio",
                     "czas_trwania_sek": 10}]},
        {"utwory": [{"tytul": "Utwór", "cena": "1",
                     "url_plik_audio": "audio", "czas_trwania_sek": True}]},
    ],
)
def test_dodawanie_albumu_odrzuca_nieprawidlowe_dane(
        client, id_uzytkownika, zmiany):
    response = client.post(
        "/api/albumy",
        json=_dane_albumu(id_uzytkownika, **zmiany),
    )

    assert response.status_code == 400


def test_dodawanie_albumu_wymaga_istniejacego_autora(client):
    response = client.post("/api/albumy", json=_dane_albumu(999))

    assert response.status_code == 404


def test_dodawanie_albumu_zapisuje_utwory_we_wlasciwej_kolejnosci(
        client, id_uzytkownika):
    album_id = _opublikuj_album(client, id_uzytkownika)

    sklad = db.session.scalars(
        select(SkladAlbumu)
        .where(SkladAlbumu.id_albumu == album_id)
        .order_by(SkladAlbumu.numer_utworu)
    ).all()

    assert [pozycja.numer_utworu for pozycja in sklad] == [1, 2]
    assert [pozycja.utwor.tytul for pozycja in sklad] == [
        "Utwór pierwszy", "Utwór drugi"]


def test_zakup_i_platnosc_nadaja_dostep_do_albumu_i_utworow(
        client, id_uzytkownika):
    album_id = _opublikuj_album(client, id_uzytkownika)
    zakup = client.post("/api/transakcje", json={
        "id_uzytkownika": id_uzytkownika,
        "id_produktow": [album_id],
    })

    assert zakup.status_code == 201
    assert zakup.get_json()["kwota_calkowita"] == "9.99"
    transakcja_id = zakup.get_json()["id"]

    platnosc = client.post(
        f"/api/transakcje/{transakcja_id}/platnosc",
        json={"sukces": True},
    )

    assert platnosc.status_code == 200
    assert platnosc.get_json() == {"status": "oplacona"}
    assert db.session.get(Transakcja, transakcja_id).status == "oplacona"
    assert db.session.get(
        BibliotekaUzytkownika, (id_uzytkownika, album_id)) is not None

    utwory = client.get(
        f"/api/uzytkownicy/{id_uzytkownika}/utwory")
    assert utwory.status_code == 200
    assert [utwor["tytul"] for utwor in utwory.get_json()] == [
        "Utwór drugi", "Utwór pierwszy"]

    ponowna_platnosc = client.post(
        f"/api/transakcje/{transakcja_id}/platnosc",
        json={"sukces": True},
    )
    assert ponowna_platnosc.status_code == 409


def test_zakup_wielu_produktow_sumuje_ceny(client, id_uzytkownika):
    pierwszy_id = _opublikuj_album(client, id_uzytkownika)
    drugi_id = _opublikuj_album(
        client, id_uzytkownika, tytul="Drugi album", cena="5.01")

    zakup = client.post("/api/transakcje", json={
        "id_uzytkownika": id_uzytkownika,
        "id_produktow": [pierwszy_id, drugi_id],
    })

    assert zakup.status_code == 201
    assert zakup.get_json()["kwota_calkowita"] == "15.00"
    transakcja = db.session.get(Transakcja, zakup.get_json()["id"])
    assert len(transakcja.pozycje) == 2


def test_zakup_bezposredni_utworu_pokazuje_go_w_bibliotece(
        client, id_uzytkownika):
    album_id = _opublikuj_album(client, id_uzytkownika)
    utwor_id = db.session.scalar(
        select(SkladAlbumu.id_utworu)
        .where(SkladAlbumu.id_albumu == album_id)
        .order_by(SkladAlbumu.numer_utworu)
    )
    zakup = client.post("/api/transakcje", json={
        "id_uzytkownika": id_uzytkownika,
        "id_produktow": [utwor_id],
    })
    transakcja_id = zakup.get_json()["id"]

    platnosc = client.post(
        f"/api/transakcje/{transakcja_id}/platnosc",
        json={"sukces": True},
    )

    assert platnosc.status_code == 200
    assert db.session.get(
        BibliotekaUzytkownika, (id_uzytkownika, utwor_id)) is not None
    utwory = client.get(
        f"/api/uzytkownicy/{id_uzytkownika}/utwory").get_json()
    assert [utwor["tytul"] for utwor in utwory] == ["Utwór pierwszy"]


def test_nieudana_platnosc_nie_nadaje_dostepu_i_mozna_ponowic(
        client, id_uzytkownika):
    album_id = _opublikuj_album(client, id_uzytkownika)
    zakup = client.post("/api/transakcje", json={
        "id_uzytkownika": id_uzytkownika,
        "id_produktow": [album_id],
    })
    transakcja_id = zakup.get_json()["id"]

    nieudana = client.post(
        f"/api/transakcje/{transakcja_id}/platnosc",
        json={"sukces": False},
    )

    assert nieudana.status_code == 402
    assert nieudana.get_json() == {"status": "oczekujaca"}
    assert db.session.get(Transakcja, transakcja_id).status == "oczekujaca"
    assert db.session.get(
        BibliotekaUzytkownika, (id_uzytkownika, album_id)) is None

    ponowiona = client.post(
        f"/api/transakcje/{transakcja_id}/platnosc",
        json={"sukces": True},
    )
    assert ponowiona.status_code == 200


def test_zakup_odrzuca_nieprawidlowe_id_i_brak_dostepnych_produktow(
        client, id_uzytkownika):
    for dane in (
        {"id_uzytkownika": id_uzytkownika, "id_produktow": []},
        {"id_uzytkownika": id_uzytkownika, "id_produktow": [True]},
    ):
        response = client.post("/api/transakcje", json=dane)
        assert response.status_code == 400

    nieistniejacy_uzytkownik = client.post("/api/transakcje", json={
        "id_uzytkownika": 999,
        "id_produktow": [1],
    })
    assert nieistniejacy_uzytkownik.status_code == 404

    response = client.post("/api/transakcje", json={
        "id_uzytkownika": id_uzytkownika,
        "id_produktow": [999],
    })
    assert response.status_code == 409


def test_zakup_odrzuca_produkt_nieaktywny_lub_juz_posiadany(
        client, id_uzytkownika):
    album_id = _opublikuj_album(client, id_uzytkownika)
    db.session.get(Produkt, album_id).czy_aktywny = False
    db.session.commit()

    nieaktywny = client.post("/api/transakcje", json={
        "id_uzytkownika": id_uzytkownika,
        "id_produktow": [album_id],
    })
    assert nieaktywny.status_code == 409

    db.session.get(Produkt, album_id).czy_aktywny = True
    db.session.add(BibliotekaUzytkownika(
        id_uzytkownika=id_uzytkownika, id_produktu=album_id))
    db.session.commit()

    posiadany = client.post("/api/transakcje", json={
        "id_uzytkownika": id_uzytkownika,
        "id_produktow": [album_id],
    })
    assert posiadany.status_code == 409


def test_platnosc_wymaga_boolean_i_istniejacej_transakcji(client):
    niepoprawne_dane = client.post(
        "/api/transakcje/1/platnosc", json={"sukces": "tak"})
    assert niepoprawne_dane.status_code == 400

    nieistniejaca = client.post(
        "/api/transakcje/999/platnosc", json={"sukces": True})
    assert nieistniejaca.status_code == 404


def test_ranking_albumow_sortuje_po_sprzedazy_i_przychodzie(
        client, id_uzytkownika):
    albumy = []
    for indeks in range(11):
        albumy.append(Produkt(
            id_autora=id_uzytkownika,
            typ_produktu="ALBUM",
            tytul=f"Album {indeks:02}",
            cena=Decimal(indeks + 1),
            czas_trwania_sek=180,
            gatunek="Rock",
            url_okladki="https://example.com/okladka.jpg",
        ))
    db.session.add_all(albumy)
    db.session.flush()

    nieaktywny = Produkt(
        id_autora=id_uzytkownika,
        typ_produktu="ALBUM",
        tytul="Nieaktywny album",
        cena=Decimal("1000.00"),
        czas_trwania_sek=180,
        gatunek="Rock",
        url_okladki="https://example.com/okladka.jpg",
        czy_aktywny=False,
    )
    inny_gatunek = Produkt(
        id_autora=id_uzytkownika,
        typ_produktu="ALBUM",
        tytul="Inny gatunek",
        cena=Decimal("1000.00"),
        czas_trwania_sek=180,
        gatunek="Pop",
        url_okladki="https://example.com/okladka.jpg",
    )
    oczekujacy = Produkt(
        id_autora=id_uzytkownika,
        typ_produktu="ALBUM",
        tytul="Nieopłacony album",
        cena=Decimal("1000.00"),
        czas_trwania_sek=180,
        gatunek="Rock",
        url_okladki="https://example.com/okladka.jpg",
    )
    db.session.add_all([nieaktywny, inny_gatunek, oczekujacy])
    db.session.flush()

    for indeks, album in enumerate(albumy):
        liczba_sprzedazy = 2 if indeks == 0 else 1
        for _ in range(liczba_sprzedazy):
            transakcja = Transakcja(
                id_kupujacego=id_uzytkownika,
                kwota_calkowita=album.cena,
                status="oplacona",
            )
            transakcja.pozycje.append(PozycjaTransakcji(
                produkt=album, cena=album.cena))
            db.session.add(transakcja)
    for album in (nieaktywny, inny_gatunek):
        transakcja = Transakcja(
            id_kupujacego=id_uzytkownika,
            kwota_calkowita=album.cena,
            status="oplacona",
        )
        transakcja.pozycje.append(PozycjaTransakcji(
            produkt=album, cena=album.cena))
        db.session.add(transakcja)
    transakcja = Transakcja(
        id_kupujacego=id_uzytkownika,
        kwota_calkowita=oczekujacy.cena,
        status="oczekujaca",
    )
    transakcja.pozycje.append(PozycjaTransakcji(
        produkt=oczekujacy, cena=oczekujacy.cena))
    db.session.add(transakcja)
    db.session.commit()

    response = client.get("/api/rankingi/albumy?gatunek=Rock")

    assert response.status_code == 200
    wyniki = response.get_json()
    assert len(wyniki) == 10
    assert wyniki[0]["tytul"] == "Album 00"
    assert wyniki[1]["tytul"] == "Album 10"
    assert "Album 01" not in [wynik["tytul"] for wynik in wyniki]
    assert not {
        "Nieaktywny album", "Inny gatunek", "Nieopłacony album"
    } & {wynik["tytul"] for wynik in wyniki}


def test_aktywne_gatunki_wymagaja_pieciu_nowych_aktywnych_utworow(
        client, id_uzytkownika):
    drugi_uzytkownik = client.post("/api/uzytkownicy", json={
        "email": "drugi@example.com",
        "nazwa": "drugi",
        "haslo": "haslo1234",
        "nazwa_wyswietlana": "Drugi",
    }).get_json()["id"]
    teraz = utcnow()
    produkty = []

    for indeks in range(5):
        produkty.append(Produkt(
            id_autora=id_uzytkownika if indeks < 3 else drugi_uzytkownik,
            typ_produktu="UTWOR",
            tytul=f"Nowy {indeks}",
            cena=Decimal("1.00"),
            url_plik_audio="https://example.com/audio.mp3",
            czas_trwania_sek=180,
            gatunek="Jazz",
            data_utworzenia=teraz - timedelta(days=indeks),
        ))
    for indeks in range(4):
        produkty.append(Produkt(
            id_autora=id_uzytkownika,
            typ_produktu="UTWOR",
            tytul=f"Za mało {indeks}",
            cena=Decimal("1.00"),
            url_plik_audio="https://example.com/audio.mp3",
            czas_trwania_sek=180,
            gatunek="Pop",
            data_utworzenia=teraz,
        ))
    produkty.append(Produkt(
        id_autora=id_uzytkownika,
        typ_produktu="UTWOR",
        tytul="Za stary",
        cena=Decimal("1.00"),
        url_plik_audio="https://example.com/audio.mp3",
        czas_trwania_sek=180,
        gatunek="Jazz",
        data_utworzenia=teraz - timedelta(days=8),
    ))
    for indeks in range(5):
        produkty.append(Produkt(
            id_autora=id_uzytkownika,
            typ_produktu="UTWOR",
            tytul=f"Nieaktywny {indeks}",
            cena=Decimal("1.00"),
            url_plik_audio="https://example.com/audio.mp3",
            czas_trwania_sek=180,
            gatunek="Jazz",
            czy_aktywny=False,
            data_utworzenia=teraz,
        ))
        produkty.append(Produkt(
            id_autora=id_uzytkownika,
            typ_produktu="ALBUM",
            tytul=f"Album {indeks}",
            cena=Decimal("1.00"),
            czas_trwania_sek=180,
            gatunek="Jazz",
            url_okladki="https://example.com/okladka.jpg",
            data_utworzenia=teraz,
        ))
    db.session.add_all(produkty)
    db.session.commit()

    response = client.get("/api/gatunki/aktywne")

    assert response.status_code == 200
    wyniki = response.get_json()
    assert [wynik["gatunek"] for wynik in wyniki] == ["Jazz"]
    assert wyniki[0]["liczba_nowych_utworow"] == 5
    assert wyniki[0]["liczba_autorow"] == 2


def test_aktywne_gatunki_wliczaja_utwor_dokladnie_sprzed_siedmiu_dni(
        client, id_uzytkownika, monkeypatch):
    import services

    teraz = utcnow()
    monkeypatch.setattr(services, "utcnow", lambda: teraz)
    produkty = [
        Produkt(
            id_autora=id_uzytkownika,
            typ_produktu="UTWOR",
            tytul=f"Utwór {indeks}",
            cena=Decimal("1.00"),
            url_plik_audio="https://example.com/audio.mp3",
            czas_trwania_sek=180,
            gatunek="Granica",
            data_utworzenia=teraz - timedelta(days=indeks),
        )
        for indeks in range(4)
    ]
    produkty.extend([
        Produkt(
            id_autora=id_uzytkownika,
            typ_produktu="UTWOR",
            tytul="Dokładnie siedem dni",
            cena=Decimal("1.00"),
            url_plik_audio="https://example.com/audio.mp3",
            czas_trwania_sek=180,
            gatunek="Granica",
            data_utworzenia=teraz - timedelta(days=7),
        ),
        Produkt(
            id_autora=id_uzytkownika,
            typ_produktu="UTWOR",
            tytul="Starszy niż siedem dni",
            cena=Decimal("1.00"),
            url_plik_audio="https://example.com/audio.mp3",
            czas_trwania_sek=180,
            gatunek="Granica",
            data_utworzenia=teraz - timedelta(days=7, seconds=1),
        ),
    ])
    db.session.add_all(produkty)
    db.session.commit()

    response = client.get("/api/gatunki/aktywne")

    assert response.status_code == 200
    assert response.get_json()[0]["liczba_nowych_utworow"] == 5