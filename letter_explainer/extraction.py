"""Ask the local LLM (through Ollama) for the facts in a letter."""

from __future__ import annotations

import ollama
from pydantic import ValidationError

from .config import LLM_MODEL
from .schema import SCHEMA, SYSTEM_PROMPT, LetterFields

OPTIONS = {
    "temperature": 0,  # always take the most likely next token -> repeatable answers
    "seed": 42,
    "num_predict": 3072,  # a normal answer is 500-800 tokens; stop a runaway answer early
}
CONTEXT_SIZES = (8192, 16384, 32768)  # tokens the model can see at once (prompt + answer)
ANSWER_ROOM = 2048  # tokens kept free for the answer


class ExtractionError(RuntimeError):
    """The model could not be reached or gave an unusable answer."""


def context_size(prompt_characters: int) -> int:
    """Smallest context window that fits the prompt plus room for the answer.

    German text averages roughly 3 characters per token. Ollama silently cuts
    off anything beyond the window, so it must never be too small; but a bigger
    window costs video memory, so do not pick the biggest by default.
    """
    needed = prompt_characters // 3 + ANSWER_ROOM
    return next((size for size in CONTEXT_SIZES if size >= needed), CONTEXT_SIZES[-1])


def extract_fields(letter_text: str, model: str = LLM_MODEL) -> LetterFields:
    """Send the letter text to the model and return the facts it found."""
    user_message = f"Letter:\n\n{letter_text}"
    try:
        response = ollama.chat(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            format=SCHEMA,  # Ollama forces the output to follow this JSON schema
            options={**OPTIONS, "num_ctx": context_size(len(SYSTEM_PROMPT) + len(user_message))},
        )
    except ConnectionError as exc:
        raise ExtractionError("Cannot reach Ollama. Is the Ollama app running?") from exc
    except ollama.ResponseError as exc:
        raise ExtractionError(f"Ollama refused the request: {exc.error}") from exc

    try:
        return LetterFields.model_validate_json(response.message.content)
    except ValidationError as exc:
        # Field names and error kinds only: the offending values may be letter text.
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'whole answer'}: {e['type']}" for e in exc.errors()[:3])
        cut_off = " The answer was cut off before it was complete." if getattr(response, "done_reason", None) == "length" else ""
        raise ExtractionError(f"The model's answer did not match the expected fields ({problems}).{cut_off}") from exc
