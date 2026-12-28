from datetime import datetime
from typing import Dict, List, Optional

from alpaca.common._deprecation import builds_from_response as _builds_from_response
from alpaca.common._deprecation import (
    deprecate_compatibility_shape as _deprecate_compatibility_shape,
)
from alpaca.common.models import ValidateBaseModel as BaseModel
from alpaca.common.types import RawData
from alpaca.data._generated.models import NewsImage
from alpaca.data.enums import NewsImageSize  # noqa: F401 — keep historical import path
from alpaca.data.models.base import BaseDataSet, TimeSeriesMixin


@_deprecate_compatibility_shape
class News(BaseModel):
    """
    News article object

    Attributes:
        id (str): News article ID
        headline (str): Headline or title of the article
        source (str): Source where the news originated from (e.g. Benzinga)
        url (Optional[str]): URL of article (if applicable)
        summary (str): Summary text for the article (may be first sentence of content)
        created_at (datetime): Date article was created (RFC 3339)
        updated_at (datetime): Date article was updated (RFC 3339)
        symbols (List[str]): List of related or mentioned symbols. May be
            empty for unsymbolized/global news, but the API always includes
            the key, so it is intentionally not defaulted here.
        content (str): Content of the news article (might contain HTML)
        author (str): Original author of news article
        images (List[NewsImage]): List of images (URLs) related to given article (may be empty)
    """

    id: int
    headline: str
    source: str
    url: Optional[str]
    summary: str
    created_at: datetime
    updated_at: datetime
    symbols: List[str]
    author: str
    content: str
    images: Optional[List[NewsImage]] = None  # only in historical

    def __init__(self, raw_data: RawData) -> None:
        """Instantiates a news article

        Args:
            raw_data (RawData): Raw unparsed news data from API.
        """

        super().__init__(**raw_data)


class NewsSet(BaseDataSet, TimeSeriesMixin):
    """
    A collection of News articles.

    Attributes:
        data (Dict[str, List[News]]): The collection of News articles.
        next_page_token (Optional[str]): The token to get the next page of data.
    """

    data: Dict[str, List[News]] = {}

    @_builds_from_response
    def __init__(self, raw_data: RawData) -> None:
        """A collection of News articles.

        Args:
            raw_data (RawData): The collection of raw news data from API.
        """
        parsed_news = {}
        articles = []

        for article in raw_data.get("news", []):
            news = News(raw_data=article)
            articles.append(news)

        parsed_news["news"] = articles

        # Only mark the token as set when the response actually carries one, so
        # an unset token stays omitted on serialization like every other data set.
        if "next_page_token" in raw_data:
            super().__init__(
                data=parsed_news, next_page_token=raw_data["next_page_token"]
            )
        else:
            super().__init__(data=parsed_news)
