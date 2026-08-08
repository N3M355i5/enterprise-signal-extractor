from dataclasses import dataclass


@dataclass
class ArticleSentence:
    article_id: str
    company_id: str
    sentence_index: int
    sentence_text: str
    char_count: int = 0
    sentence_id: int | None = None
