from dataclasses import dataclass, field
import json
import time
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

BASE_VIEW_URL = "https://elearning.dhbw-ravensburg.de/mod/quiz/view.php?id="
QUIZ_IDS = range(424776, 424790)  # 424776 bis 424789 inklusive

# Trage hier dein aktuelles MoodleSession-Cookie aus dem Browser ein:
MOODLE_SESSION_COOKIE = "HIER_DEIN_MOODLESESSION_COOKIE_EINTRAGEN"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}

COOKIES = {
    "MoodleSession": MOODLE_SESSION_COOKIE,
}


@dataclass
class QuestionItem:
    quiz_id: int
    quiz_title: str
    source_url: str
    question_id: str
    prompt: str
    options: list[str] = field(default_factory=list)


def get_soup(session: requests.Session, url: str) -> BeautifulSoup:
    resp = session.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")


def extract_questions_from_soup(
    soup: BeautifulSoup, quiz_id: int, quiz_title: str, source_url: str
) -> list[QuestionItem]:
    items: list[QuestionItem] = []
    for q_div in soup.select("div.que"):
        q_id = q_div.get("id", "").strip()
        q_text_el = q_div.select_one(".qtext")
        prompt = q_text_el.get_text(" ", strip=True) if q_text_el else ""

        options = []
        for opt in q_div.select(".answer .r0, .answer .r1, .answer label"):
            txt = opt.get_text(" ", strip=True)
            if txt and txt not in options:
                options.append(txt)

        if prompt or options:
            items.append(
                QuestionItem(
                    quiz_id=quiz_id,
                    quiz_title=quiz_title,
                    source_url=source_url,
                    question_id=q_id,
                    prompt=prompt,
                    options=options,
                )
            )
    return items


def crawl_all_quizzes() -> list[QuestionItem]:
    all_questions: list[QuestionItem] = []

    with requests.Session() as session:
        session.cookies.update(COOKIES)

        for quiz_id in QUIZ_IDS:
            view_url = f"{BASE_VIEW_URL}{quiz_id}"
            print(f"[Quiz {quiz_id}] Lade Übersicht: {view_url}")

            try:
                view_soup = get_soup(session, view_url)
            except requests.RequestException as exc:
                print(f"  -> Fehler beim Laden von {view_url}: {exc}")
                continue

            title_el = view_soup.select_one(
                "h1, .page-header-headings h1, .quizattemptsummary h2"
            )
            quiz_title = (
                title_el.get_text(" ", strip=True) if title_el else f"Quiz {quiz_id}"
            )

            # Falls Fragen direkt auf view.php liegen, gleich mitnehmen
            all_questions.extend(
                extract_questions_from_soup(view_soup, quiz_id, quiz_title, view_url)
            )

            # Links zu review.php oder attempt.php auf der Übersichtsseite suchen
            target_urls: list[str] = []
            for a in view_soup.select("a[href]"):
                href = a.get("href", "")
                if "/mod/quiz/review.php" in href or "/mod/quiz/attempt.php" in href:
                    full_url = urljoin(view_url, href)
                    if full_url not in target_urls:
                        target_urls.append(full_url)

            print(f"  -> Titel: {quiz_title} | Gefundene Versuch-/Review-Links: {len(target_urls)}")

            # Alle Seiten eines Versuchs (inkl. Paginierung) abklappern
            visited_pages: set[str] = set()
            queue: list[str] = list(target_urls)

            while queue:
                page_url = queue.pop(0)
                if page_url in visited_pages:
                    continue
                visited_pages.add(page_url)

                try:
                    page_soup = get_soup(session, page_url)
                except requests.RequestException as exc:
                    print(f"     Fehler bei {page_url}: {exc}")
                    continue

                extracted = extract_questions_from_soup(
                    page_soup, quiz_id, quiz_title, page_url
                )
                all_questions.extend(extracted)

                for nav_a in page_soup.select(
                    "a.mod_quiz-next-nav, .qnbutton[href], .othernav a[href]"
                ):
                    nav_href = nav_a.get("href")
                    if nav_href:
                        next_url = urljoin(page_url, nav_href)
                        if next_url not in visited_pages and next_url not in queue:
                            queue.append(next_url)

                time.sleep(0.8)

            time.sleep(0.8)

    return all_questions


def save_outputs(questions: list[QuestionItem]) -> None:
    # 1. JSON-Export
    with open("moodle_fragen.json", "w", encoding="utf-8") as f:
        json.dump([q.__dict__ for q in questions], f, ensure_ascii=False, indent=2)

    # 2. Gut lesbare Markdown-Übersicht
    with open("moodle_lernuebersicht.md", "w", encoding="utf-8") as f:
        f.write("# Moodle Lernübersicht (Quiz-IDs 424776–424789)\n\n")
        current_quiz = None
        counter = 0

        for q in questions:
            if q.quiz_id != current_quiz:
                current_quiz = q.quiz_id
                counter = 0
                f.write(f"\n## {q.quiz_title} (ID: {q.quiz_id})\n\n")

            counter += 1
            f.write(f"### Frage {counter}\n\n")
            f.write(f"{q.prompt}\n\n")
            for opt in q.options:
                f.write(f"- {opt}\n")
            f.write("\n")


if __name__ == "__main__":
    results = crawl_all_quizzes()
    save_outputs(results)
    print(f"\nFertig. Insgesamt {len(results)} Frageblöcke in 'moodle_lernuebersicht.md' und 'moodle_fragen.json' gespeichert.")