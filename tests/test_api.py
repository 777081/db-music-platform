from extensions import db
from models import Uzytkownik


def test_rejestracja_zapisuje_uzytkownika(id_uzytkownika):
    uzytkownik = db.session.get(Uzytkownik, id_uzytkownika)

    assert uzytkownik.email == "jan@example.com"
    assert uzytkownik.hash_hasla != "haslo1234"
    assert uzytkownik.profil.nazwa_wyswietlana == "Jan"


def test_nowy_uzytkownik_ma_pusta_biblioteke(client, id_uzytkownika):
    response = client.get(f"/api/uzytkownicy/{id_uzytkownika}/utwory")

    assert response.status_code == 200
    assert response.get_json() == []