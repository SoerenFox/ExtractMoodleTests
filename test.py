from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse
import requests
from bs4 import BeautifulSoup

LOGIN_URL = "https://elearning.dhbw-ravensburg.de/login/index.php"
BASE_VIEW_URL = "https://elearning.dhbw-ravensburg.de/mod/quiz/view.php?id="
QUIZ_IDS = range(424776, 424790)  # 424776 bis 424789 inklusive
ENV_FILE = Path(__file__).with_name(".env")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
}


@dataclass
class QuestionItem:
    quiz_id: int
    quiz_title: str
    question_id: str
    page_number: int | None
    prompt: str
    options: list[str] = field(default_factory=list)
    source_url: str = ""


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
        creds[key.strip()] = value.strip().strip('"').strip("'")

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
    return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))


def get_page_param(url: str) -> int | None:
    query = parse_qs(urlparse(url).query)
    if "page" in query and query["page"]:
        try:
            return int(query["page"][0])
        except ValueError:
            return None
    return None


def detect_total_pages(soup: BeautifulSoup) -> int | None:
    title_txt = soup.title.string.strip() if soup.title and soup.title.string else ""
    match = re.search(r"Seite\s+\d+\s+von\s+(\d+)", title_txt, re.IGNORECASE)
    return int(match.group(1)) if match else None


def extract_options(q_div: BeautifulSoup) -> list[str]:
    options: list[str] = []

    # 1. Standard Single-/Multiple-Choice-Antworten
    for opt in q_div.select(".answer .r0, .answer .r1"):
        txt = " ".join(opt.get_text(" ", strip=True).split())
        if txt and txt not in options:
            options.append(txt)

    if options:
        return options

    # 2. Zuordnungsfragen mit Dropdowns (<select>)
    selects = q_div.select(".answer select")
    if selects:
        choices = [
            " ".join(opt.get_text(" ", strip=True).split())
            for opt in selects[0].select("option")
            if opt.get("value") not in (None, "", "0")
        ]
        for row in q_div.select(".answer tr"):
            label_el = row.select_one("td.text, label")
            if label_el:
                row_label = " ".join(label_el.get_text(" ", strip=True).split())
                if row_label:
                    suffix = f" [Auswahl: {', '.join(choices)}]" if choices else ""
                    entry = f"{row_label}{suffix}"
                    if entry not in options:
                        options.append(entry)
        if options:
            return options

    # 3. Fallback auf Labels
    for lbl in q_div.select(".answer label"):
        txt = " ".join(lbl.get_text(" ", strip=True).split())
        if txt and txt not in options:
            options.append(txt)

    return options


def extract_questions_from_page(
    soup: BeautifulSoup, quiz_id: int, quiz_title: str, page_url: str
) -> list[QuestionItem]:
    page_param = get_page_param(page_url)
    page_number = (page_param + 1) if page_param is not None else 1

    items: list[QuestionItem] = []
    for q_div in soup.select("div.que"):
        q_id = q_div.get("id", "").strip()
        q_text_el = q_div.select_one(".qtext")
        prompt = (
            " ".join(q_text_el.get_text(" ", strip=True).split()) if q_text_el else ""
        )
        options = extract_options(q_div)

        if prompt or options:
            items.append(
                QuestionItem(
                    quiz_id=quiz_id,
                    quiz_title=quiz_title,
                    question_id=q_id,
                    page_number=page_number,
                    prompt=prompt,
                    options=options,
                    source_url=page_url,
                )
            )
    return items


def crawl_quizzes(session: requests.Session) -> list[QuestionItem]:
    all_questions: list[QuestionItem] = []

    for quiz_id in QUIZ_IDS:
        view_url = f"{BASE_VIEW_URL}{quiz_id}"
        print(f"\n=== Quiz {quiz_id} ===")

        try:
            view_resp = session.get(view_url, timeout=20, allow_redirects=True)
            view_resp.raise_for_status()
        except requests.RequestException as exc:
            print(f"  Fehler beim Laden von {view_url}: {exc}")
            continue

        view_soup = BeautifulSoup(view_resp.text, "html.parser")
        title_el = view_soup.select_one(
            "h1, .page-header-headings h1, .quizattemptsummary h2"
        )
        quiz_title = (
            " ".join(title_el.get_text(" ", strip=True).split())
            if title_el
            else f"Quiz {quiz_id}"
        )
        print(f"  Titel: {quiz_title}")

        start_action = None
        start_data: dict[str, str] = {}
        for form in view_soup.select("form"):
            action = urljoin(view_resp.url, form.get("action", ""))
            if "/mod/quiz/startattempt.php" in action:
                start_action = action
                start_data = {
                    inp.get("name"): inp.get("value", "")
                    for inp in form.select("input[name]")
                }
                break

        if not start_action:
            print("  Kein startattempt.php-Formular gefunden (ggf. nicht freigeschaltet oder kein Versuch möglich).")
            continue

        try:
            first_resp = session.post(
                start_action, data=start_data, timeout=20, allow_redirects=True
            )
            first_resp.raise_for_status()
        except requests.RequestException as exc:
            print(f"  Fehler beim Starten/Fortsetzen des Versuchs: {exc}")
            continue

        first_soup = BeautifulSoup(first_resp.text, "html.parser")
        total_pages = detect_total_pages(first_soup) or 1

        # Alle Seiten 0 .. total_pages-1 in Reihenfolge abrufen
        page_urls_to_visit: list[str] = []
        seen_urls: set[str] = set()
        for p_idx in range(total_pages):
            u = set_page_param(first_resp.url, p_idx)
            if u not in seen_urls:
                seen_urls.add(u)
                page_urls_to_visit.append(u)

        seen_question_ids: set[str] = set()
        quiz_questions: list[QuestionItem] = []

        for p_url in page_urls_to_visit:
            if p_url == first_resp.url:
                p_soup = first_soup
            else:
                try:
                    p_resp = session.get(p_url, timeout=20, allow_redirects=True)
                    p_resp.raise_for_status()
                except requests.RequestException as exc:
                    print(f"  Fehler auf Seite {p_url}: {exc}")
                    continue
                p_soup = BeautifulSoup(p_resp.text, "html.parser")
                time.sleep(0.5)

            for item in extract_questions_from_page(p_soup, quiz_id, quiz_title, p_url):
                dedup_key = item.question_id or f"{item.page_number}:{item.prompt}"
                if dedup_key not in seen_question_ids:
                    seen_question_ids.add(dedup_key)
                    quiz_questions.append(item)

        print(f"  Extrahierte Fragen ({total_pages} Seite(n)): {len(quiz_questions)}")
        all_questions.extend(quiz_questions)
        time.sleep(0.7)

    return all_questions


def save_outputs(questions: list[QuestionItem]) -> None:
    out_dir = Path(__file__).parent
    json_path = out_dir / "moodle_fragen.json"
    md_path = out_dir / "moodle_lernuebersicht.md"

    json_path.write_text(
        json.dumps([q.__dict__ for q in questions], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    lines: list[str] = [
        "# Moodle Lernübersicht (Quiz-IDs 424776–424789)\n"
    ]
    current_quiz: int | None = None
    q_num = 0

    for q in questions:
        if q.quiz_id != current_quiz:
            current_quiz = q.quiz_id
            q_num = 0
            lines.append(f"\n## {q.quiz_title} (ID: {q.quiz_id})\n")

        q_num += 1
        page_info = f" – Seite {q.page_number}" if q.page_number else ""
        lines.append(f"### Frage {q_num}{page_info}\n")
        if q.prompt:
            lines.append(f"{q.prompt}\n")
        for opt in q.options:
            lines.append(f"- {opt}")
        lines.append("")

    md_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def main() -> None:
    username, password = load_credentials(ENV_FILE)

    with requests.Session() as session:
        session.headers.update(HEADERS)

        login_page = session.get(LOGIN_URL, timeout=20)
        login_page.raise_for_status()
        login_soup = BeautifulSoup(login_page.text, "html.parser")
        token_el = login_soup.select_one("input[name='logintoken']")
        logintoken = (
            token_el["value"] if token_el and token_el.has_attr("value") else ""
        )

        post_resp = session.post(
            LOGIN_URL,
            data={"username": username, "password": password, "logintoken": logintoken},
            timeout=20,
            allow_redirects=True,
        )
        post_resp.raise_for_status()

        questions = crawl_quizzes(session)
        save_outputs(questions)
        print(
            f"\nFertig! Insgesamt {len(questions)} Fragen in 'moodle_lernuebersicht.md' "
            f"und 'moodle_fragen.json' gespeichert."
        )


if __name__ == "__main__":
    main()