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


def find_startattempt_form(soup: BeautifulSoup, base_url: str) -> tuple[str | None, dict[str, str]]:
    for form in soup.select("form"):
        action = urljoin(base_url, form.get("action", ""))
        if "/mod/quiz/startattempt.php" in action:
            data = {
                inp.get("name"): inp.get("value", "")
                for inp in form.select("input[name]")
            }
            return action, data
    return None, {}


def parse_questions(soup: BeautifulSoup) -> list[dict]:
    found = []
    for q_div in soup.select("div.que"):
        q_id = q_div.get("id", "").strip()
        q_text_el = q_div.select_one(".qtext")
        prompt = q_text_el.get_text(" ", strip=True) if q_text_el else ""

        options = []
        for opt in q_div.select(".answer .r0, .answer .r1, .answer label"):
            txt = opt.get_text(" ", strip=True)
            if txt and txt not in options:
                options.append(txt)

        found.append({"id": q_id, "prompt": prompt, "options": options})
    return found


def main() -> None:
    username = input("DHBW-Anmeldename: ").strip()
    password = input("Kennwort: ")

    with requests.Session() as session:
        session.headers.update(HEADERS)

        login_page = session.get(LOGIN_URL, timeout=20)
        login_page.raise_for_status()
        login_soup = BeautifulSoup(login_page.text, "html.parser")
        token_el = login_soup.select_one("input[name='logintoken']")
        logintoken = token_el["value"] if token_el and token_el.has_attr("value") else ""

        post_resp = session.post(
            LOGIN_URL,
            data={"username": username, "password": password, "logintoken": logintoken},
            timeout=20,
            allow_redirects=True,
        )
        post_resp.raise_for_status()

        view_resp = session.get(QUIZ_URL, timeout=20, allow_redirects=True)
        view_resp.raise_for_status()
        view_soup = BeautifulSoup(view_resp.text, "html.parser")

        action_url, form_data = find_startattempt_form(view_soup, view_resp.url)
        if not action_url:
            print("Kein startattempt.php-Formular gefunden.")
            return

        attempt_resp = session.post(
            action_url, data=form_data, timeout=20, allow_redirects=True
        )
        attempt_resp.raise_for_status()
        attempt_soup = BeautifulSoup(attempt_resp.text, "html.parser")

        print("Aktuelle URL:", attempt_resp.url)
        print(
            "Seitentitel:",
            attempt_soup.title.string.strip()
            if attempt_soup.title and attempt_soup.title.string
            else "Kein Titel",
        )

        questions = parse_questions(attempt_soup)
        print("Anzahl Fragen auf dieser Seite:", len(questions))

        for idx, q in enumerate(questions, start=1):
            print(f"\n--- Frage {idx} ({q['id']}) ---")
            print(q["prompt"])
            for opt in q["options"]:
                print(f"  * {opt}")

        next_links = [
            urljoin(attempt_resp.url, a["href"])
            for a in attempt_soup.select("a[href]")
            if "/mod/quiz/attempt.php" in a["href"]
        ]
        print("\nWeitere attempt.php-Links auf der Seite:", next_links[:5])


if __name__ == "__main__":
    main()