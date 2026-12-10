from pathlib import Path
import re
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse
import requests
from bs4 import BeautifulSoup

LOGIN_URL = "https://elearning.dhbw-ravensburg.de/login/index.php"
QUIZ_URL = "https://elearning.dhbw-ravensburg.de/mod/quiz/view.php?id=424776"
ENV_FILE = Path(__file__).with_name(".env")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
}


def load_credentials(env_path: Path) -> tuple[str, str]:
    if not env_path.exists():
        raise FileNotFoundError(
            f"Credential-Datei nicht gefunden: {env_path}\n"
            "Lege dort eine .env-Datei mit MOODLE_USERNAME=... und MOODLE_PASSWORD=... an."
        )

    creds: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        creds[key] = value

    username = creds.get("MOODLE_USERNAME", "")
    password = creds.get("MOODLE_PASSWORD", "")
    if not username or not password:
        raise ValueError(
            "In der .env-Datei müssen MOODLE_USERNAME und MOODLE_PASSWORD gesetzt sein."
        )
    return username, password


def set_page_param(url: str, page_index: int) -> str:
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    query["page"] = [str(page_index)]
    new_query = urlencode(query, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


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


def detect_total_pages(soup: BeautifulSoup) -> int | None:
    title_txt = soup.title.string.strip() if soup.title and soup.title.string else ""
    match = re.search(r"Seite\s+\d+\s+von\s+(\d+)", title_txt, re.IGNORECASE)
    return int(match.group(1)) if match else None


def main() -> None:
    username, password = load_credentials(ENV_FILE)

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

        action_url = None
        form_data: dict[str, str] = {}
        for form in view_soup.select("form"):
            action = urljoin(view_resp.url, form.get("action", ""))
            if "/mod/quiz/startattempt.php" in action:
                action_url = action
                form_data = {
                    inp.get("name"): inp.get("value", "")
                    for inp in form.select("input[name]")
                }
                break

        if not action_url:
            print("Kein startattempt.php-Formular gefunden.")
            return

        page0_resp = session.post(
            action_url, data=form_data, timeout=20, allow_redirects=True
        )
        page0_resp.raise_for_status()
        page0_soup = BeautifulSoup(page0_resp.text, "html.parser")

        total_pages = detect_total_pages(page0_soup)
        print(f"Start-URL: {page0_resp.url} | Erkannte Seitenzahl: {total_pages or 'unbekannt'}")

        all_q = parse_questions(page0_soup)
        for q in all_q:
            print(f"\n[Seite 1] {q['id']}: {q['prompt']}")
            for opt in q["options"]:
                print(f"  * {opt}")

        if total_pages and total_pages > 1:
            for page_idx in range(1, total_pages):
                next_url = set_page_param(page0_resp.url, page_idx)
                p_resp = session.get(next_url, timeout=20, allow_redirects=True)
                p_resp.raise_for_status()
                p_soup = BeautifulSoup(p_resp.text, "html.parser")
                p_questions = parse_questions(p_soup)
                all_q.extend(p_questions)
                for q in p_questions:
                    print(f"\n[Seite {page_idx + 1}] {q['id']}: {q['prompt']}")
                    for opt in q["options"]:
                        print(f"  * {opt}")

        print(f"\nGesamtfragen in Quiz 424776: {len(all_q)}")


if __name__ == "__main__":
    main()