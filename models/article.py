from dataclasses import dataclass


@dataclass
class Article:
    article_id: str
    company_id: str
    title: str
    text: str
    semantic: str
    product: str
    source: str
    publication_date: str
