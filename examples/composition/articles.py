"""Select comments by article number on any Hug interface."""

from dataclasses import dataclass

import hug


@dataclass
class Article:
    number: int


def load_article(article_id: int) -> Article:
    return Article(article_id)


@hug.managed()
@hug.inject(article=load_article)
def comments(article: Article) -> str:
    """Show public comments for one article."""
    return f"Comments for article {article.number}"
