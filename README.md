# Moodle Quiz Study Overview Exporter

This Python script logs into a Moodle instance, iterates over a configured range of quiz activities, starts or resumes quiz attempts, visits all pages of each attempt, and exports the extracted questions and answer options into **Markdown** (`moodle_lernuebersicht.md`) and **JSON** (`moodle_fragen.json`).

---

## Context

* **Course:** TSA24
* **Module:** Fahrerassistenzsysteme

---

## Prerequisites & `.env` File (Required)

The script requires a **`.env` file** in the same directory as the script (`ENV_FILE = Path(__file__).with_name(".env")`). Without this file, execution stops with a `FileNotFoundError`; without both required variables, it raises a `ValueError`.

### `.env` File Format

Create a file named `.env` in the script folder with the following content:

```env
MOODLE_USERNAME=your_username
MOODLE_PASSWORD=your_password

```

Notes on the `.env` file:

* Do not place spaces directly around the `=` sign.
* Leading or trailing single or double quotes around values are stripped when loaded.
* Blank lines and lines starting with `#` are ignored.
* Keep the `.env` file local and exclude it from shared folders or version control.

### Required Python Packages

* Python 3.13 (or a compatible Python 3 release)
* `requests`
* `beautifulsoup4`

Install via `pip`:

```bash
pip install requests beautifulsoup4

```

---

## Usage

Run the script from the terminal inside the project directory:

```bash
python your_script_name.py

```

After completion, two output files are created in the same directory:

* `moodle_lernuebersicht.md` – readable study overview grouped by quiz title, ID, question, and options.
* `moodle_fragen.json` – structured data containing `quiz_id`, `quiz_title`, `question_id`, `page_number`, `prompt`, `options`, and `source_url`.

---

## Adapting to Other Courses or Instances

To apply the script to other courses, tests, or Moodle instances, modify the following parts:

1. **Moodle instance endpoints:**
* `LOGIN_URL` – login URL of the target Moodle instance.
* `BASE_VIEW_URL` – quiz view base URL (`.../mod/quiz/view.php?id=`).


2. **Quiz IDs:**
* `QUIZ_IDS` – target ID range (e.g., `range(start_id, end_id + 1)`) or an explicit list of IDs.


3. **Credentials and `.env` path:**
* `MOODLE_USERNAME` and `MOODLE_PASSWORD` inside `.env`.
* `ENV_FILE` – path to the `.env` file if stored elsewhere.


4. **HTML selectors for themes or question types:**
* Question containers (`div.que`), question text (`.qtext`), and answer elements (`.answer .r0, .answer .r1`, `.answer select`, `.answer label`) in `extract_options()` and `extract_questions_from_page()`.


5. **Page-count detection in `<title>`:**
* Regex pattern `Seite <n> von <total>` in `detect_total_pages()` for other languages or title formats.


6. **Request delays:**
* `time.sleep(...)` intervals (`0.5` and `0.7` seconds) depending on server response times.



---

## Notes & Limitations

* Authentication uses standard form login against `/login/index.php` with `logintoken` and `requests.Session()`. Instances using external SSO redirects (such as SAML, Shibboleth, or OAuth) are not handled by a plain form `POST`.
* Only questions visible on the retrieved attempt pages are extracted.
* Intended for personal study use in compliance with applicable course and institution rules.