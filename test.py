from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

LOGIN_URL = "https://elearning.dhbw-ravensburg.de/login/index.php"
QUIZ_URL = "https://elearning.dhbw-ravensburg.de/mod/quiz/view.php?id=424776"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
}


def main() -> None:
    username = input("DHBW-Anmeldename: ").strip()
    password = input("Kennwort: ")

    with requests.Session() as session:
        session.headers.update(HEADERS)

        # 1. Login-Seite laden und logintoken auslesen
        login_page = session.get(LOGIN_URL, timeout=20)
        login_page.raise_for_status()
        login_soup = BeautifulSoup(login_page.text, "html.parser")

        token_el = login_soup.select_one("input[name='logintoken']")
        logintoken = token_el["value"] if token_el and token_el.has_attr("value") else ""

        payload = {
            "username": username,
            "password": password,
            "logintoken": logintoken,
        }

        # 2. Login absenden
        post_resp = session.post(LOGIN_URL, data=payload, timeout=20, allow_redirects=True)
        post_resp.raise_for_status()

        # Prüfen, ob noch auf der Login-Seite gelandet
        check_soup = BeautifulSoup(post_resp.text, "html.parser")
        still_login = bool(check_soup.select_one("input[name='password']"))
        print("Nach Login - URL:", post_resp.url)
        print("Noch auf Login-Seite?:", still_login)

        if still_login:
            print("Login fehlgeschlagen (ggf. SSO/SAML-Weiterleitung nötig statt Formular-POST).")
            return

        # 3. Jetzt das einzelne Quiz (424776) aufrufen
        quiz_resp = session.get(QUIZ_URL, timeout=20, allow_redirects=True)
        quiz_soup = BeautifulSoup(quiz_resp.text, "html.parser")

        print("Quiz Status:", quiz_resp.status_code)
        print("Quiz Finale URL:", quiz_resp.url)
        print(
            "Quiz Titel:",
            quiz_soup.title.string.strip()
            if quiz_soup.title and quiz_soup.title.string
            else "Kein Titel",
        )

        links = [
            urljoin(quiz_resp.url, a["href"])
            for a in quiz_soup.select("a[href]")
            if "/mod/quiz/review.php" in a["href"] or "/mod/quiz/attempt.php" in a["href"]
        ]
        print("Gefundene Versuch-/Review-Links:", links[:5])


if __name__ == "__main__":
    main()