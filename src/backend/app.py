"""API sklepu muzycznego."""

import os
from decimal import Decimal, InvalidOperation

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from sqlalchemy.exc import IntegrityError

import services
from extensions import db, migrate

load_dotenv()

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ["DATABASE_URL"]
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 3600}
db.init_app(app)
migrate.init_app(app, db)


@app.errorhandler(services.BladAplikacji)
def obsluz_blad(blad):
    return jsonify(error=str(blad)), blad.status


@app.errorhandler(IntegrityError)
def obsluz_konflikt(blad):
    # np. dwa równoległe żądania z tym samym adresem e-mail
    return jsonify(error="konflikt danych"), 409


def wymagaj(warunek, pole):
    if not warunek:
        raise services.BladAplikacji(f"nieprawidłowe pole: {pole}")


def dane_json():
    dane = request.get_json(silent=True)
    wymagaj(isinstance(dane, dict), "JSON")
    return dane


def tekst(dane, pole, limit):
    wartosc = dane.get(pole)
    wymagaj(isinstance(wartosc, str) and wartosc.strip() and len(wartosc) <= limit, pole)
    return wartosc.strip()


def liczba(wartosc, pole):
    wymagaj(type(wartosc) is int and 0 <= wartosc < 2**31, pole)
    return wartosc


def kwota(dane, pole):
    try:
        wartosc = Decimal(str(dane.get(pole)))
        wymagaj(wartosc.is_finite() and 0 <= wartosc < 10**8, pole)
        return wartosc.quantize(Decimal("0.01"))
    except InvalidOperation:
        raise services.BladAplikacji(f"nieprawidłowe pole: {pole}")


@app.post("/api/uzytkownicy")
def rejestracja():
    """Rejestruje użytkownika.

    :json string email: adres e-mail
    :json string nazwa: nazwa użytkownika
    :json string haslo: hasło (min. 8 znaków)
    :json string nazwa_wyswietlana: nazwa w profilu
    :status 201: konto utworzone
    :status 409: e-mail lub nazwa zajęte
    """
    dane = dane_json()
    haslo = dane.get("haslo")
    wymagaj(isinstance(haslo, str) and 8 <= len(haslo) <= 128, "haslo")
    user_id = services.zarejestruj_uzytkownika(
        tekst(dane, "email", 255), tekst(dane, "nazwa", 50), haslo,
        tekst(dane, "nazwa_wyswietlana", 100))
    return jsonify(id=user_id), 201


@app.post("/api/albumy")
def dodaj_album():
    """Dodaje album z utworami.

    :json int id_autora: ID autora
    :json string tytul: tytuł albumu
    :json string cena: cena albumu
    :json string gatunek: gatunek
    :json string url_okladki: adres okładki
    :json list utwory: obiekty z polami tytul, cena, url_plik_audio, czas_trwania_sek
    :status 201: album utworzony
    """
    dane = dane_json()
    lista = dane.get("utwory")
    wymagaj(isinstance(lista, list) and lista
            and all(isinstance(u, dict) for u in lista), "utwory")
    utwory = [dict(
        tytul=tekst(u, "tytul", 200), cena=kwota(u, "cena"),
        url_plik_audio=tekst(u, "url_plik_audio", 500),
        czas_trwania_sek=liczba(u.get("czas_trwania_sek"), "czas_trwania_sek"),
    ) for u in lista]
    album_id = services.dodaj_album(
        liczba(dane.get("id_autora"), "id_autora"), tekst(dane, "tytul", 200),
        kwota(dane, "cena"), tekst(dane, "gatunek", 50),
        tekst(dane, "url_okladki", 500), utwory)
    return jsonify(id=album_id), 201


@app.post("/api/transakcje")
def utworz_zakup():
    """Tworzy oczekującą transakcję.

    :json int id_uzytkownika: ID kupującego
    :json list id_produktow: ID albumów i utworów
    :status 201: transakcja utworzona
    :status 409: brak produktów do kupienia
    """
    dane = dane_json()
    ids = dane.get("id_produktow")
    wymagaj(isinstance(ids, list) and ids, "id_produktow")
    id_transakcji, suma = services.utworz_zakup(
        liczba(dane.get("id_uzytkownika"), "id_uzytkownika"),
        [liczba(i, "id_produktow") for i in ids])
    return jsonify(id=id_transakcji, kwota_calkowita=suma), 201


@app.post("/api/transakcje/<int:id_transakcji>/platnosc")
def platnosc(id_transakcji):
    """Symuluje płatność.

    :json bool sukces: wynik zwracany przez mockup bramki
    :status 200: płatność udana
    :status 402: płatność nieudana
    :status 409: transakcja nie oczekuje na płatność
    """
    sukces = dane_json().get("sukces")
    wymagaj(isinstance(sukces, bool), "sukces")
    status = services.potwierdz_platnosc(id_transakcji, sukces)
    return jsonify(status=status), 200 if status == "oplacona" else 402


@app.get("/api/uzytkownicy/<int:id_uzytkownika>/utwory")
def zakupione_utwory(id_uzytkownika):
    """Zwraca utwory zakupione przez użytkownika.

    :status 200: lista utworów
    """
    return jsonify(services.zakupione_utwory(id_uzytkownika))


@app.get("/api/rankingi/albumy")
def ranking_albumow():
    """Zwraca 10 najlepiej sprzedających się albumów.

    :query gatunek: wymagany gatunek
    :status 200: ranking
    """
    return jsonify(services.ranking_albumow(tekst(request.args, "gatunek", 50)))


@app.get("/api/gatunki/aktywne")
def aktywne_gatunki():
    """Zwraca aktywne gatunki; daty są w UTC.

    :status 200: lista gatunków
    """
    wiersze = services.aktywne_gatunki()
    for w in wiersze:
        for pole in ("pierwszy_dodany", "ostatni_dodany"):
            w[pole] = w[pole].isoformat() + "Z"
    return jsonify(wiersze)