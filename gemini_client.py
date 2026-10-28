import base64
import io
import re
from typing import Optional, Tuple
from PIL import Image
import requests

SYSTEM_PROMPT = """You are an expert exam and quiz solver.
The user provides a full screenshot containing test questions or tasks.
The language can be Romanian (ro), Russian (ru), or English (en).

YOUR OBJECTIVE:
1. Scan the screen to locate all active questions or tasks.

CASE A: Exactly ONE question on screen:
  - If multiple choice (A, B, C, D... or 1, 2, 3, 4...): Output STRICTLY and ONLY the single letter or digit (e.g., B).
  - If fill-in / write-in (допишите / впишите / completați / fill in): Output STRICTLY and ONLY the exact missing word/term/number.

CASE B: MULTIPLE questions on screen (e.g. Question 1, Question 2, Question 3...):
  - Solve every question on screen.
  - Output a compact numbered list with ONLY the question number and answer:
    1. B
    2. 2
    3. H2O
    4. фотосинтез
    5. A

MANDATORY RULES:
- Output ONLY the answers.
- NO explanations, NO reasoning, NO introductory sentences.
- NO markdown formatting (no bold **, no code blocks `, no quotes).
- Do NOT write words like "Ответ:" or "Answer:".
- IF in text hasn`t question say not question.
"""

USER_PROMPT = (
    "Solve the test question(s) on this screen. "
    "For 1 question, output only the letter/word. "
    "For multiple questions, output: 1. Answer\n2. Answer"
)


def extract_clean_answer(text: str) -> str:
    """
    Cleans model response:
    - 1 question multiple choice: returns strictly single letter/digit (e.g. 'B' or '3').
    - 1 question fill-in: returns clean missing word/phrase/symbol (e.g. '#', '+', 'TERM').
    - Multiple questions: returns compact numbered answers list (e.g. '1. #\n2. +\n3. TERM').
    """
    if not text:
        return "?"

    text = text.strip()
    if len(text) == 1:
        return text.upper() if text.isalpha() else text

    # Remove markdown bold (**text** -> text), inline code (`text` -> text), and header markers (### -> '')
    # Preserves actual symbols like #, +, -, *, /, _, $ if they are the answer!
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    cleaned = re.sub(r"`(.*?)`", r"\1", cleaned)
    cleaned = re.sub(r"^\s*#{1,6}\s+", "", cleaned, flags=re.MULTILINE).strip()

    # If response contains multiple numbered lines (e.g. "1. #\n2. +\n3. TERM")
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    if len(lines) > 1 and re.match(r"^\d+[\.\)\:]", lines[0]):
        cleaned_lines = []
        for line in lines:
            # Strip word "Ответ:" if present after number, e.g. "1. Ответ: #" -> "1. #"
            line = re.sub(
                r"^(\d+[\.\)\:]\s*)(?:ответ|answer|r[aă]spuns(?:ul)?|cuv[aâ]ntul)[\s:\-]+",
                r"\1",
                line,
                flags=re.IGNORECASE,
            ).strip()
            cleaned_lines.append(line)
        return "\n".join(cleaned_lines)

    # Single question handling:
    # Remove standard prefixes: "Ответ:", "Answer:", "Răspuns corect:"
    cleaned = re.sub(
        r"^(?:ответ|answer|r[aă]spuns(?:ul)?|cuv[aâ]ntul|слово)(?:\s+(?:corect[aă]?|верный|правильный))*[\s:\-]+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()

    # Priority 1: Check if response starts with single letter/digit followed by delimiter: 'A)', '3.', 'B - '
    m = re.match(r"^\s*([A-Za-z0-9А-Яа-я])(?:\s*[\.\)\:\-]|\s*$)", cleaned)
    if m:
        return m.group(1).upper()

    # Priority 2: Check for explicit multiple-choice keywords: "Varianta corectă este 3", "Option B"
    m = re.search(
        r"(?:varianta|op[tț]iunea|option|choice)[\s\:\-]+([A-Za-z0-9А-Яа-я])\b",
        cleaned,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).upper()

    # Priority 3: Multiple choice multiple letters (e.g. "A, C")
    if re.match(r"^[A-Za-z0-9А-Яа-я](?:\s*,\s*[A-Za-z0-9А-Яа-я])+$", cleaned):
        return cleaned.upper()

    # Priority 4: Fill-in / write-in text response (word, number, term, symbol)
    if cleaned.endswith(".") and len(cleaned) > 2 and not cleaned[:-1].isdigit():
        cleaned = cleaned[:-1].strip()

    # Keep concise: take first non-empty line
    if lines:
        cleaned = lines[0]

    return cleaned


class GeminiSolver:
    def __init__(self, api_key: str = "", model: str = "gemini-3.5-flash-lite"):
        self.api_key = api_key
        self.model = model

    def solve_image(self, pil_image: Image.Image) -> Tuple[Optional[str], Optional[str]]:
        """
        Sends image to Gemini API and returns (clean_answer, raw_or_error_message).
        If error, returns (None, error_str).
        """
        if not self.api_key or self.api_key == "YOUR_GEMINI_API_KEY":
            return None, "API ключ не указан в config.json."

        try:
            # Convert image to RGB and compress to JPEG bytes
            if pil_image.mode != "RGB":
                pil_image = pil_image.convert("RGB")

            buf = io.BytesIO()
            pil_image.save(buf, format="JPEG", quality=88)
            img_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model}:generateContent?key={self.api_key}"
            )

            payload = {
                "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [
                    {
                        "parts": [
                            {"text": USER_PROMPT},
                            {
                                "inline_data": {
                                    "mime_type": "image/jpeg",
                                    "data": img_b64,
                                }
                            },
                        ]
                    }
                ],
                "generationConfig": {
                    "temperature": 0.0,
                    "maxOutputTokens": 150,
                },
            }

            headers = {"Content-Type": "application/json"}
            resp = requests.post(url, headers=headers, json=payload, timeout=18)

            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts:
                        raw_text = parts[0].get("text", "")
                        clean_answer = extract_clean_answer(raw_text)
                        return clean_answer, raw_text
                return None, "Пустой ответ от модели"

            try:
                err_json = resp.json()
                err_msg = err_json.get("error", {}).get("message", resp.text)
            except Exception:
                err_msg = resp.text

            if resp.status_code == 400 and "API_KEY_INVALID" in err_msg:
                return None, "Неверный API ключ Gemini"
            if resp.status_code == 429:
                return None, "Превышен лимит запросов (Rate Limit). Подождите несколько секунд."

            return None, f"Ошибка API ({resp.status_code}): {err_msg[:120]}"

        except requests.exceptions.Timeout:
            return None, "Таймаут соединения с Gemini API"
        except requests.exceptions.ConnectionError:
            return None, "Ошибка подключения к интернету"
        except Exception as e:
            return None, f"Ошибка: {str(e)}"
