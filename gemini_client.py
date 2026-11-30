import base64
import io
import re
import time
from typing import Any, Dict, List, Optional, Tuple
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


DECISION_API_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
DECISION_VALID_RESOLUTIONS = ("low", "medium", "high", "ultra_high")
DECISION_API_MAX_CHOICES = 255


def _ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def is_decision_model(model: str) -> bool:
    return "decision" in (model or "").strip().lower()


def build_decision_structure_questions(
    max_questions: int = 12,
    max_options: int = 12,
) -> Dict[str, Any]:
    """
    Pass 1 (structure discovery): detects how many quiz questions are visible on
    screen (0..max_questions) and, for each question, its exact number of options
    (2..max_options) and selection mode (single vs multiple).
    """
    max_q = max(1, min(DECISION_API_MAX_CHOICES - 1, int(max_questions)))
    max_o = max(2, min(DECISION_API_MAX_CHOICES - 1, int(max_options)))

    questions: Dict[str, Any] = {
        "question_count": {
            "type": "choice",
            "instructions": (
                "Focus on the main content area of the screen (ignore browser tabs, "
                "sidebars, or quiz navigation number grids). Count how many distinct "
                "quiz/test questions with selectable answer options (radio buttons or "
                "checkboxes) are visible on the screen from top to bottom. "
                "Choose 0 if no quiz question with selectable options is visible."
            ),
            "criteria": {
                "0": "0 quiz questions visible",
                **{
                    str(k): f"Exactly {k} quiz question(s) visible"
                    for k in range(1, max_q + 1)
                },
            },
        }
    }

    for q in range(1, max_q + 1):
        ord_q = _ordinal(q)
        questions[f"q{q}_option_count"] = {
            "type": "choice",
            "instructions": (
                f"Look at the {ord_q} quiz question from the top in the main content area "
                "(ignore browser UI and navigation sidebars). Count how many selectable "
                f"answer options (radio buttons or checkboxes) belong to the {ord_q} question. "
                f"Choose 0 if fewer than {q} questions exist on screen."
            ),
            "criteria": {
                "0": f"No {ord_q} question",
                **{str(n): f"{n} options" for n in range(2, max_o + 1)},
            },
        }
        questions[f"q{q}_mode"] = {
            "type": "choice",
            "instructions": (
                f"For the {ord_q} quiz question from the top, does it require selecting "
                "a single answer ('Select one', circular radio buttons, True/False) or "
                "multiple answers ('Select one or more', square checkboxes)?"
            ),
            "criteria": {
                "single": "Single choice ('Select one', circular radio buttons, True/False).",
                "multiple": "Multi-select ('Select one or more', square checkboxes, check all that apply).",
            },
        }

    return questions


def parse_decision_structure(
    answers: Dict[str, Any],
    max_questions: int = 12,
    max_options: int = 12,
) -> List[Tuple[int, int, str]]:
    """
    Parses Pass 1 structure discovery response into a list of
    (question_index_1based, option_count, selection_mode) tuples.
    Returns [] if no quiz question is present.
    """
    if not isinstance(answers, dict) or not answers:
        return []

    q_count_ans = answers.get("question_count", {})
    raw_q_count = q_count_ans.get("choice", "0") if isinstance(q_count_ans, dict) else "0"
    try:
        q_count = int(raw_q_count)
    except (TypeError, ValueError):
        q_count = 0

    q_count = max(0, min(int(max_questions), q_count))
    if q_count == 0:
        return []

    specs: List[Tuple[int, int, str]] = []
    max_o = max(2, int(max_options))

    for q in range(1, q_count + 1):
        opt_ans = answers.get(f"q{q}_option_count", {})
        n_opts = 0
        if isinstance(opt_ans, dict):
            try:
                n_opts = int(opt_ans.get("choice", 0))
            except (TypeError, ValueError):
                n_opts = 0
            if n_opts < 2:
                probs = opt_ans.get("probabilities", {})
                if isinstance(probs, dict):
                    valid = {
                        int(k): float(v)
                        for k, v in probs.items()
                        if str(k).isdigit() and 2 <= int(k) <= max_o
                    }
                    if valid:
                        n_opts = max(valid, key=lambda k: valid[k])

        if n_opts < 2:
            n_opts = 4
        n_opts = max(2, min(max_o, n_opts))

        mode_ans = answers.get(f"q{q}_mode", {})
        mode = mode_ans.get("choice", "single") if isinstance(mode_ans, dict) else "single"
        if mode not in ("single", "multiple"):
            mode = "single"

        specs.append((q, n_opts, mode))

    return specs


def build_decision_solve_questions(specs: List[Tuple[int, int, str]]) -> Dict[str, Any]:
    """
    Pass 2 (dynamic solver): builds tailored questions with exact option counts
    for every detected question on screen (1 or many), avoiding probability leakage
    to non-existent options.
    """
    total_q = len(specs)
    questions: Dict[str, Any] = {}

    for q_idx, n_opts, mode in specs:
        if total_q == 1:
            q_ref = "the quiz question on screen"
        else:
            q_ref = (
                f"Question #{q_idx} (the {_ordinal(q_idx)} quiz question from the top "
                f"out of {total_q} questions visible on screen)"
            )

        if mode == "single":
            questions[f"q{q_idx}_answer"] = {
                "type": "choice",
                "instructions": (
                    f"Solve {q_ref} (the text may be in Romanian, Russian, or English; "
                    "ignore browser UI and sidebars). "
                    f"Its {n_opts} answer options are numbered 1 to {n_opts} from top to bottom. "
                    "Select the single correct option number."
                ),
                "criteria": {
                    str(k): f"Option {k} ({_ordinal(k)} from the top) is correct."
                    for k in range(1, n_opts + 1)
                },
            }
        else:
            for i in range(1, n_opts + 1):
                questions[f"q{q_idx}_opt_{i}"] = {
                    "type": "choice",
                    "instructions": (
                        f"Solve {q_ref} (the text may be in Romanian, Russian, or English; "
                        "ignore browser UI and sidebars). "
                        "This is a multi-select question where MULTIPLE options can be correct simultaneously. "
                        f"Its {n_opts} answer options are numbered 1 to {n_opts} from top to bottom. "
                        f"Focus ONLY on option #{i} ({_ordinal(i)} checkbox from the top) and judge it independently: "
                        f"is option #{i} a correct answer that should be checked, or an incorrect answer?"
                    ),
                    "criteria": {
                        "correct": f"Option #{i} is factually true / satisfies the question and should be checked.",
                        "incorrect": f"Option #{i} is factually false / does not satisfy the question and should NOT be checked.",
                    },
                }

    return questions


def parse_decision_solve_answers(
    answers: Dict[str, Any],
    specs: List[Tuple[int, int, str]],
    multi_threshold: float = 0.45,
    multi_maybe_threshold: float = 0.35,
    show_confidence: bool = False,
) -> Tuple[str, str]:
    """
    Interprets Pass 2 Decisions API answers into a concise HUD string:
    - Single question on screen: '2' or '2, 4' (or '1, 3?, 5' for borderline candidates)
    - Multiple questions on screen: '1. 2\\n2. 2, 4\\n3. 3'
    """
    if not isinstance(answers, dict) or not answers or not specs:
        return "?", "Empty solve answers"

    per_question_answers: List[str] = []
    debug_parts: List[str] = []

    for q_idx, n_opts, mode in specs:
        if mode == "multiple":
            opt_probs: Dict[int, float] = {}
            for i in range(1, n_opts + 1):
                item = answers.get(f"q{q_idx}_opt_{i}", {})
                if isinstance(item, dict):
                    probs = item.get("probabilities")
                    if isinstance(probs, dict) and "correct" in probs:
                        opt_probs[i] = float(probs["correct"])
                    elif "noul" in item:
                        opt_probs[i] = float(item["noul"])
                    elif item.get("choice") == "correct":
                        opt_probs[i] = float(item.get("confidence", 1.0))
                    elif item.get("choice") == "incorrect":
                        opt_probs[i] = 1.0 - float(item.get("confidence", 1.0))

            confident = [i for i in range(1, n_opts + 1) if opt_probs.get(i, 0.0) >= multi_threshold]
            maybe_cutoff = min(multi_threshold, multi_maybe_threshold)
            borderline = [
                i
                for i in range(1, n_opts + 1)
                if maybe_cutoff <= opt_probs.get(i, 0.0) < multi_threshold
            ]

            if not confident and not borderline and opt_probs:
                confident = [max(opt_probs, key=lambda k: opt_probs[k])]

            selected_items = sorted(set(confident) | set(borderline))
            if not selected_items:
                ans_text = "?"
            else:
                tokens = []
                for i in selected_items:
                    is_maybe = i in borderline and i not in confident
                    mark = "?" if is_maybe else ""
                    if show_confidence:
                        tokens.append(f"{i}{mark} ({round(opt_probs.get(i, 0.0) * 100)}%)")
                    else:
                        tokens.append(f"{i}{mark}")
                ans_text = ", ".join(tokens)

            per_question_answers.append(ans_text)
            probs_dbg = {i: round(opt_probs.get(i, 0.0), 3) for i in range(1, n_opts + 1)}
            debug_parts.append(f"Q{q_idx}(multi/{n_opts})={ans_text} {probs_dbg}")
        else:
            ans_item = answers.get(f"q{q_idx}_answer", {})
            valid_keys = {str(k) for k in range(1, n_opts + 1)}
            probs_map: Dict[str, float] = {}
            selected: Optional[str] = None
            conf = 0.0

            if isinstance(ans_item, dict):
                raw_probs = ans_item.get("probabilities", {})
                if isinstance(raw_probs, dict):
                    probs_map = {k: float(v) for k, v in raw_probs.items() if k in valid_keys}

                choice = str(ans_item.get("choice", "")).strip()
                if choice in valid_keys:
                    selected = choice
                    conf = probs_map.get(choice, float(ans_item.get("confidence", 0.0)))
                elif probs_map:
                    selected = max(probs_map, key=lambda k: probs_map[k])
                    conf = probs_map[selected]

            if not selected:
                ans_text = "?"
            elif show_confidence:
                ans_text = f"{selected} ({round(conf * 100)}%)"
            else:
                ans_text = selected

            per_question_answers.append(ans_text)
            debug_parts.append(f"Q{q_idx}(single/{n_opts})={ans_text}({conf:.2f})")

    if len(per_question_answers) == 1:
        clean_output = per_question_answers[0]
    else:
        clean_output = "\n".join(
            f"{idx}. {ans}" for idx, ans in enumerate(per_question_answers, start=1)
        )

    return clean_output, " | ".join(debug_parts)


class GeminiSolver:
    def __init__(
        self,
        api_key: str = "",
        model: str = "gemini-3.5-flash-lite",
        decision_resolution: str = "high",
        decision_max_questions: int = 12,
        decision_max_options: int = 12,
        decision_multi_threshold: float = 0.45,
        decision_multi_maybe_threshold: float = 0.35,
        decision_show_confidence: bool = False,
    ):
        self.api_key = api_key
        self.model = model
        res = str(decision_resolution or "high").strip().lower()
        self.decision_resolution = res if res in DECISION_VALID_RESOLUTIONS else "high"
        self.decision_max_questions = max(1, min(DECISION_API_MAX_CHOICES - 1, int(decision_max_questions)))
        self.decision_max_options = max(2, min(DECISION_API_MAX_CHOICES - 1, int(decision_max_options)))
        self.decision_multi_threshold = float(decision_multi_threshold)
        self.decision_multi_maybe_threshold = float(decision_multi_maybe_threshold)
        self.decision_show_confidence = bool(decision_show_confidence)
        self._pass1_questions = build_decision_structure_questions(
            max_questions=self.decision_max_questions,
            max_options=self.decision_max_options,
        )

    @property
    def is_decision_mode(self) -> bool:
        return is_decision_model(self.model)

    @staticmethod
    def _encode_image_b64(pil_image: Image.Image) -> str:
        if pil_image.mode != "RGB":
            pil_image = pil_image.convert("RGB")
        buf = io.BytesIO()
        pil_image.save(buf, format="JPEG", quality=88)
        return base64.b64encode(buf.getvalue()).decode("utf-8")

    @staticmethod
    def _format_api_error(resp: requests.Response) -> str:
        try:
            err_json = resp.json()
            err_msg = err_json.get("error", {}).get("message", resp.text)
        except Exception:
            err_msg = resp.text

        if resp.status_code == 400 and "API_KEY_INVALID" in err_msg:
            return "Неверный API ключ Gemini"
        if resp.status_code == 429:
            return "Превышен лимит запросов (Rate Limit). Подождите несколько секунд."
        return f"Ошибка API ({resp.status_code}): {err_msg[:120]}"

    def solve_image(self, pil_image: Image.Image) -> Tuple[Optional[str], Optional[str]]:
        """
        Sends image to Gemini API (Decisions API for gemini-decision-* models,
        or generateContent API for standard Gemini models) and returns
        (clean_answer, raw_or_error_message).
        If error, returns (None, error_str).
        """
        if not self.api_key or self.api_key == "YOUR_GEMINI_API_KEY":
            return None, "API ключ не указан в config.json."

        if self.is_decision_mode:
            return self._solve_with_decisions(pil_image)
        return self._solve_with_generate_content(pil_image)

    def _post_decisions(
        self,
        session: requests.Session,
        img_b64: str,
        questions: Dict[str, Any],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "input": [
                {
                    "type": "image",
                    "data": img_b64,
                    "mime_type": "image/jpeg",
                    "resolution": self.decision_resolution,
                }
            ],
            "questions": questions,
        }
        resp = session.post(DECISION_API_URL, headers=headers, json=payload, timeout=20)
        if resp.status_code != 200:
            return None, self._format_api_error(resp)

        data = resp.json()
        answers = data.get("answers", {})
        if not answers:
            return None, "Пустой ответ от модели Decision"
        return answers, None

    def _solve_with_decisions(self, pil_image: Image.Image) -> Tuple[Optional[str], Optional[str]]:
        try:
            img_b64 = self._encode_image_b64(pil_image)
            t0 = time.perf_counter()

            with requests.Session() as session:
                # Pass 1: discover how many questions are on screen and each question's option count & mode
                p1_answers, err = self._post_decisions(session, img_b64, self._pass1_questions)
                if err or p1_answers is None:
                    return None, err

                t1 = time.perf_counter()
                specs = parse_decision_structure(
                    p1_answers,
                    max_questions=self.decision_max_questions,
                    max_options=self.decision_max_options,
                )
                if not specs:
                    p1_ms = (t1 - t0) * 1000
                    print(f"[Decision] Q=0 -> not question [{p1_ms:.0f}ms]")
                    return "not question", "Q=0"

                # Pass 2: dynamically solve every detected question with its exact option count
                p2_questions = build_decision_solve_questions(specs)
                p2_answers, err = self._post_decisions(session, img_b64, p2_questions)
                if err or p2_answers is None:
                    return None, err

            t2 = time.perf_counter()
            clean_answer, debug_info = parse_decision_solve_answers(
                p2_answers,
                specs,
                multi_threshold=self.decision_multi_threshold,
                multi_maybe_threshold=self.decision_multi_maybe_threshold,
                show_confidence=self.decision_show_confidence,
            )
            p1_ms = (t1 - t0) * 1000
            p2_ms = (t2 - t1) * 1000
            tot_ms = (t2 - t0) * 1000
            print(f"[Decision] {debug_info} [p1={p1_ms:.0f}ms p2={p2_ms:.0f}ms tot={tot_ms:.0f}ms]")
            return clean_answer, debug_info

        except requests.exceptions.Timeout:
            return None, "Таймаут соединения с Gemini Decisions API"
        except requests.exceptions.ConnectionError:
            return None, "Ошибка подключения к интернету"
        except Exception as e:
            return None, f"Ошибка: {str(e)}"

    def _solve_with_generate_content(self, pil_image: Image.Image) -> Tuple[Optional[str], Optional[str]]:
        try:
            img_b64 = self._encode_image_b64(pil_image)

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
                    "maxOutputTokens": 1000,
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

            return None, self._format_api_error(resp)

        except requests.exceptions.Timeout:
            return None, "Таймаут соединения с Gemini API"
        except requests.exceptions.ConnectionError:
            return None, "Ошибка подключения к интернету"
        except Exception as e:
            return None, f"Ошибка: {str(e)}"
