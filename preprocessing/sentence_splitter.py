"""
Sentence splitting for news articles.

Uses spaCy sentencizer (lightweight, no parser/NER). Long articles are chunked
below spaCy's max_length; regex fallback if a chunk still fails.
"""

from __future__ import annotations

import re

from spacy.lang.en import English

# spaCy default max_length is 1_000_000 chars
MAX_CHUNK_CHARS = 900_000
MIN_SENTENCE_LEN = 20
MAX_SENTENCE_LEN = 2000


class SentenceSplitter:
    def __init__(self):
        self.nlp = English()
        self.nlp.add_pipe("sentencizer")
        self.nlp.max_length = 1_100_000

    def split(self, article) -> list[str]:
        text = (article.text or "").strip()
        if not text:
            return []

        sentences: list[str] = []
        for chunk in _text_chunks(text):
            for sent in self._split_chunk(chunk):
                cleaned = sent.strip()
                if len(cleaned) < MIN_SENTENCE_LEN:
                    continue
                if len(cleaned) <= MAX_SENTENCE_LEN:
                    sentences.append(cleaned)
                else:
                    # Very long "sentence" — likely bad HTML; sub-split
                    for part in _regex_split(cleaned):
                        if MIN_SENTENCE_LEN <= len(part) <= MAX_SENTENCE_LEN:
                            sentences.append(part)
        return sentences

    def _split_chunk(self, chunk: str) -> list[str]:
        try:
            doc = self.nlp(chunk)
            return [s.text.strip() for s in doc.sents if s.text.strip()]
        except Exception:
            return _regex_split(chunk)


def _text_chunks(text: str):
    if len(text) <= MAX_CHUNK_CHARS:
        yield text
        return

    start = 0
    while start < len(text):
        end = min(start + MAX_CHUNK_CHARS, len(text))
        if end < len(text):
            # Prefer paragraph break, then sentence break
            para = text.rfind("\n\n", start + 1, end)
            if para > start:
                end = para + 2
            else:
                dot = text.rfind(". ", start + MAX_CHUNK_CHARS // 2, end)
                if dot > start:
                    end = dot + 2
        yield text[start:end]
        start = end


def _regex_split(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if p.strip()]
