"""Everything the agent may say: fixed, versioned and translated (INT-02, INT-10, INT-11)."""

from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

from app.core.enums import Language

_FILES = {Language.EN: "en.yaml", Language.HI: "hi.yaml", Language.MR: "mr.yaml"}


class Bank(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    texts: dict[str, str]
    faq_words: dict[str, list[str]]


@cache
def load_bank(language: Language) -> Bank:
    path = Path(__file__).parent / "bank_texts" / _FILES[language]
    return Bank.model_validate(yaml.safe_load(path.read_text("utf-8")))


def say(key: str, language: Language, **values: str) -> str:
    return load_bank(language).texts[key].format(**values)


def rupees(paise: int) -> str:
    """₹3,50,000: the last three digits, then pairs."""
    whole, rest = divmod(paise, 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    pairs = [head[max(i - 2, 0) : i] for i in range(len(head), 0, -2)][::-1]
    return "₹" + ",".join([*pairs, tail]) + (f".{rest:02d}" if rest else "")
