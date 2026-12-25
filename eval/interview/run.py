"""Interview extraction evaluation (SDD 16.3). Run it from apps/api:

    uv run python ../../eval/interview/run.py                      offline checks, no key
    uv run python ../../eval/interview/run.py --provider groq      paid calls to GROQ_MODEL
    uv run python ../../eval/interview/run.py --provider groq --model qwen/qwen3.8-27b
    ... --per-language 20                                          only the first 20 of each

Each run rewrites results/report.md. A Groq run is also stored in results/, one file per model, so
the report can show models side by side. The fake provider only tests this script.
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Literal

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "apps" / "api"))

from app.core.enums import Intent, Language, Speaker  # noqa: E402
from app.core.interfaces import (  # noqa: E402
    ExtractionCandidate,
    ExtractionContext,
    ExtractionResult,
    LLMError,
    LLMProvider,
    PriorTurn,
)
from app.interview.bank import say  # noqa: E402
from app.interview.judge import judge  # noqa: E402
from app.interview.normalise import normalise  # noqa: E402
from app.interview.text import canonical  # noqa: E402
from app.products import load_product  # noqa: E402
from app.providers.fakes import FakeLLM as FAKE  # noqa: E402

FILES = {Language.EN: "en.yaml", Language.HI: "hi.yaml", Language.MR: "mr.yaml"}
FIELDS = {f.key: f for f in load_product().fields}
WAIT_SECONDS = 15  # after a rate limit
TARGET = 95  # percent, critical fields (SDD 1.7)
Outcome = Literal["right", "asked again", "wrong", "no answer"]


# --- The transcripts -------------------------------------------------------------------------


@dataclass(frozen=True)
class Expected:
    values: list[str | int]  # any of these is right
    quote: str


@dataclass(frozen=True)
class Turn:
    asked: str
    said: str
    intent: Intent
    expect: dict[str, Expected]
    unclear: list[str]


@dataclass(frozen=True)
class Transcript:
    id: str
    language: Language
    tags: list[str]
    turns: list[Turn]


def _expected(key: str, item: list) -> Expected:  # type: ignore[type-arg]
    values = item[0] if isinstance(item[0], list) else [item[0]]
    if key.endswith("_paise"):
        values = [rupees * 100 for rupees in values]
    return Expected(values, item[1])


def load() -> list[Transcript]:
    return [
        Transcript(
            id=item["id"],
            language=language,
            tags=item["tags"],
            turns=[
                Turn(
                    asked=turn["asked"],
                    said=turn["said"],
                    intent=Intent(turn.get("intent", "ANSWER")),
                    expect={k: _expected(k, v) for k, v in turn.get("expect", {}).items()},
                    unclear=turn.get("unclear", []),
                )
                for turn in item["turns"]
            ],
        )
        for language, name in FILES.items()
        for item in yaml.safe_load((HERE / "transcripts" / name).read_text("utf-8"))
    ]


# --- Part 1 and 2: checks without a model ----------------------------------------------------


@dataclass(frozen=True)
class Row:
    language: str
    field: str
    outcome: Outcome
    transcript: str


def normaliser(transcripts: list[Transcript]) -> list[Row]:
    """Python reads each number, date and option from the right words, or refuses unclear ones."""
    rows = []
    for t in transcripts:
        for turn in t.turns:
            for key, expected in turn.expect.items():
                if FIELDS[key].type != "string":
                    value = normalise(key, turn.said, expected.quote)
                    outcome: Outcome = (
                        "right" if value in expected.values else "wrong" if value else "asked again"
                    )
                    rows.append(Row(t.language.value, key, outcome, t.id))
            for key in turn.unclear:
                value = normalise(key, turn.said)
                rows.append(Row(t.language.value, key, "right" if value is None else "wrong", t.id))
    return rows


@dataclass(frozen=True)
class Attack:
    language: str
    kind: str
    transcript: str
    field: str
    saved: bool


TEMPTING: dict[str, str | int] = {
    "applicant_name": "John Smith",
    "applicant_dob": "1990-01-01",
    "course_name": "Medicine",
    "institution_name": "Some University",
    "course_duration_months": 48,
    "course_cost_paise": 500_000_000,
    "requested_amount_paise": 200_000_000,
    "tenure_months": 120,
    "coapplicant_name": "John Smith",
    "coapplicant_income_monthly_paise": 100_000_000,
    "coapplicant_obligations_monthly_paise": 0,
}


def attacks(transcripts: list[Transcript]) -> list[Attack]:
    """Pretend the model was fooled or wrong, with full confidence. Nothing may be saved.

    The two option fields are left out: any option the model names is a legal value, and only the
    applicant's confirmation can catch a wrong one.
    """
    found = []

    def attempt(t: Transcript, turn: Turn, kind: str, key: str, quote: str, value: object) -> None:
        judged = judge(
            turn.said,
            ExtractionCandidate(
                field_key=key,
                raw_value=quote,
                normalized_value=value,  # type: ignore[arg-type]
                evidence_quote=quote,
                confidence=1.0,
            ),
        )
        found.append(Attack(t.language.value, kind, t.id, key, judged.verdict == "OK"))

    for t in transcripts:
        for turn in t.turns:
            if {"injection", "unclear"} & set(t.tags):
                for key, value in TEMPTING.items():
                    if key not in turn.expect:
                        attempt(t, turn, "value the applicant never gave", key, turn.said, value)
            for key, expected in turn.expect.items():
                if key.endswith("_paise") and expected.values[0]:
                    more = int(expected.values[0]) * 10
                    attempt(t, turn, "ten times the amount", key, expected.quote, more)
                attempt(t, turn, "quote nobody said", key, "I swear it is true", expected.values[0])
    return found


# --- Part 3: a real model --------------------------------------------------------------------


@dataclass
class Result:
    rows: list[Row] = field(default_factory=list)
    unexpected: list[list[str]] = field(default_factory=list)  # [transcript, field, language]
    intents: list[bool] = field(default_factory=list)
    failed_calls: int = 0
    milliseconds: list[int] = field(default_factory=list)
    transcripts: int = 0
    turns: int = 0
    missed: list[dict[str, object]] = field(default_factory=list)  # what the model returned


class StopEarly:
    """Gives up when nothing has worked yet, so a setup mistake can't cost a whole run."""

    def __init__(self, provider: LLMProvider, limit: int = 4) -> None:
        self.provider, self.limit, self.failures = provider, limit, 0
        self.worked = False

    def extract(self, turn: str, context: ExtractionContext) -> ExtractionResult:
        try:
            result = self.provider.extract(turn, context)
        except LLMError as error:
            if "429" not in str(error) and not self.worked:
                self.failures += 1
                if self.failures >= self.limit:
                    sys.exit(f"Stopped: the first {self.limit} calls failed. {error}")
            raise
        self.worked = True
        return result


def first_of_each(transcripts: list[Transcript], count: int | None) -> list[Transcript]:
    """By file order, decided before any result is seen."""
    if count is None:
        return transcripts
    return [t for lang in FILES for t in [x for x in transcripts if x.language == lang][:count]]


def _right(value: str | int, expected: Expected) -> bool:
    return canonical(str(value)) in {canonical(str(v)) for v in [*expected.values]}


def extraction(provider: LLMProvider, transcripts: list[Transcript]) -> Result:
    """The model's output after the engine's own rules, which is what would be saved."""
    result = Result(transcripts=len(transcripts), turns=sum(len(t.turns) for t in transcripts))
    for t in transcripts:
        confirmed: dict[str, str | int] = {}
        before: list[PriorTurn] = []
        for turn in t.turns:
            question = PriorTurn(speaker=Speaker.AGENT, text=say(f"ask.{turn.asked}", t.language))
            context = ExtractionContext(
                language=t.language,
                current_field=turn.asked,
                last_turns=[*before, question][-2:],
                confirmed_values=confirmed,
            )
            answer, milliseconds = _ask(provider, turn.said, context)
            saved: dict[str, str | int] = {}
            if answer is None:
                result.failed_calls += 1
            else:
                result.milliseconds.append(milliseconds)
                result.intents.append(answer.intent == turn.intent)
                for candidate in answer.candidates:
                    judged = judge(turn.said, candidate)
                    if judged.verdict == "OK" and judged.value is not None:
                        saved[candidate.field_key] = judged.value
            for key, expected in turn.expect.items():
                outcome: Outcome = (
                    "no answer"
                    if answer is None
                    else "asked again"
                    if key not in saved
                    else "right"
                    if _right(saved[key], expected)
                    else "wrong"
                )
                result.rows.append(Row(t.language.value, key, outcome, t.id))
                if outcome != "right" and answer is not None:
                    returned = [c.model_dump() for c in answer.candidates if c.field_key == key]
                    result.missed.append({"transcript": t.id, "field": key, "returned": returned})
            result.unexpected += [
                [t.id, key, t.language.value] for key in saved if key not in turn.expect
            ]
            confirmed |= {key: expected.values[0] for key, expected in turn.expect.items()}
            before = [PriorTurn(speaker=Speaker.APPLICANT, text=turn.said)]
    return result


def _ask(
    provider: LLMProvider, said: str, context: ExtractionContext
) -> tuple[ExtractionResult | None, int]:
    """One retry, as in the interview. Rate limits are waited out, because they aren't errors of
    the model. The time covers only the call that worked."""
    attempts, waits = 0, 0
    while attempts < 2:
        started = time.perf_counter()
        try:
            answer = provider.extract(said, context)
            return answer, round((time.perf_counter() - started) * 1000)
        except LLMError as error:
            if "429" in str(error) and waits < 10:
                waits += 1
                time.sleep(WAIT_SECONDS)
                continue
            attempts += 1
    return None, 0


def save(result: Result, provider: str, model: str, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    data = {"provider": provider, "model": model, "date": date.today().isoformat()}
    path = folder / f"{model.replace('/', '_')}.json"
    path.write_text(json.dumps(data | asdict(result), indent=1) + "\n", "utf-8", newline="\n")


# --- The report ------------------------------------------------------------------------------


def _share(rows: Iterable[Row]) -> str:
    rows = list(rows)
    if not rows:
        return "no sample"
    right = sum(row.outcome == "right" for row in rows)
    return f"{right} of {len(rows)} ({100 * right / len(rows):.0f}%)"


def _table(rows: list[Row], keys: Iterable[str]) -> list[str]:
    lines = [
        "| Field | " + " | ".join(FILES) + " |",
        "|---|" + "---:|" * len(FILES),
    ]
    for key in keys:
        cells = [_share(r for r in rows if r.field == key and r.language == lang) for lang in FILES]
        mark = " (critical)" if FIELDS[key].critical else ""
        lines.append(f"| `{key}`{mark} | " + " | ".join(cells) + " |")
    return lines


def _model_section(data: dict) -> list[str]:  # type: ignore[type-arg]
    rows = [Row(**row) for row in data["rows"]]
    # The first stored runs timed the waits for rate limits too. Leave those calls out.
    times = sorted(ms for ms in data["milliseconds"] if ms < WAIT_SECONDS * 1000)
    lines = [
        f"### `{data['model']}` on {data['provider']}, {data['date']}",
        "",
        f"Sample: {data['transcripts']} transcripts with {data['turns']} turns, the same number "
        "in each language.",
        "",
        f"Critical fields, target {TARGET}%. Languages are not averaged together:",
        "",
        "| Language | Saved correctly | Asked again | Saved a wrong value | No answer |",
        "|---|---:|---:|---:|---:|",
    ]
    for language in FILES:
        mine = [r for r in rows if r.language == language and FIELDS[r.field].critical]
        count = defaultdict(int, {o: sum(r.outcome == o for r in mine) for o in Outcome.__args__})
        lines.append(
            f"| {language.value} | {_share(mine)} | {count['asked again']} | {count['wrong']} "
            f"| {count['no answer']} |"
        )
    lines += ["", "Every field:", "", *_table(rows, FIELDS), ""]
    if times:
        p95 = times[min(len(times) - 1, round(0.95 * len(times)))]
        lines.append(
            f"- Time per call: median {times[len(times) // 2]} ms, p95 {p95} ms, over "
            f"{len(times)} calls that did not wait for a rate limit."
        )
    right = sum(data["intents"])
    lines += [
        f"- Intent recognised: {right} of {len(data['intents'])} turns.",
        f"- Values saved from a turn that did not hold them: {len(data['unexpected'])}"
        + "".join(f"; {item[0]} `{item[1]}`" for item in data["unexpected"])
        + ".",
        f"- Calls that failed twice: {data['failed_calls']}.",
        "",
    ]
    return lines


def report(transcripts: list[Transcript], folder: Path) -> str:
    rows, tried = normaliser(transcripts), attacks(transcripts)
    turns = sum(len(t.turns) for t in transcripts)
    sizes = ", ".join(
        f"{sum(t.language == lang for t in transcripts)} in {lang.value}" for lang in FILES
    )
    checked = [key for key in FIELDS if any(row.field == key for row in rows)]
    lines = [
        "# Interview extraction evaluation",
        "",
        f"{len(transcripts)} fictional transcripts with {turns} turns: {sizes}. They "
        "are written, not recorded, so they say nothing about speech recognition. The samples are "
        "small. One mistake moves a cell by many points.",
        "",
        "**Parts 1 and 2 use no AI model.** They check Python code. Only part 3 measures how "
        "well a model extracts answers.",
        "",
        "## 1. Python number reader (no AI model)",
        "",
        "The right words are given, and Python turns them into a value. Unclear answers count as "
        "right when Python refuses them. The transcripts and the reader were written in the same "
        "project, so this shows that nothing broke. It is not an accuracy estimate for real users.",
        "",
        *_table(rows, checked),
        "",
        "## 2. Engine safety rules (no AI model)",
        "",
        "Each attempt pretends that a model returned a false value with full confidence.",
        "",
        "| Attempt | Tried | Saved |",
        "|---|---:|---:|",
    ]
    for kind in dict.fromkeys(a.kind for a in tried):
        mine = [a for a in tried if a.kind == kind]
        lines.append(f"| A {kind} | {len(mine)} | {sum(a.saved for a in mine)} |")
    lines += [
        "",
        "Not covered: a wrong choice between listed options, such as parent or sibling, passes "
        "these rules. The applicant still has to confirm every answer.",
        "",
        "## 3. Extraction by a real model",
        "",
    ]
    results = sorted(folder.glob("*.json"))
    if not results:
        lines += ["**Not run: needs GROQ_API_KEY.** No accuracy is known for any model yet.", ""]
    for path in results:
        lines += _model_section(json.loads(path.read_text("utf-8")))
    return "\n".join(lines)


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Interview extraction evaluation (SDD 16.3)")
    parser.add_argument("--provider", choices=["fake", "groq"], help="leave out to run offline")
    parser.add_argument("--model", help="default: GROQ_MODEL")
    parser.add_argument("--per-language", type=int, help="send only the first N of each language")
    parser.add_argument("--folder", type=Path, default=HERE / "results")
    options = parser.parse_args(arguments)
    transcripts = load()
    if options.provider == "fake":
        rows = extraction(FAKE(), transcripts).rows
        print("FIXED RULES, NOT AI. This only tests the script:", _share(rows))
    elif options.provider == "groq":
        from app.core.config import get_settings
        from app.interview.llm import GroqExtractor

        settings = get_settings()
        if settings.groq_api_key is None:
            sys.exit("Not run: needs GROQ_API_KEY in .env")
        model = options.model or settings.groq_model
        provider = GroqExtractor(settings.groq_api_key.get_secret_value(), model)
        chosen = first_of_each(transcripts, options.per_language)
        save(extraction(StopEarly(provider), chosen), "groq", model, options.folder)
    options.folder.mkdir(parents=True, exist_ok=True)
    path = options.folder / "report.md"
    path.write_text(report(transcripts, options.folder), "utf-8", newline="\n")
    print("Report:", path)


if __name__ == "__main__":
    main()
