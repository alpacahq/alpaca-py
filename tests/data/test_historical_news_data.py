import urllib.parse
from datetime import datetime, timezone

import pytest

from alpaca.data.historical import NewsClient
from alpaca.data.models.news import NewsSet
from alpaca.data.requests import NewsRequest


def test_news_client_requires_credentials():
    with pytest.raises(ValueError, match="You must supply a method of authentication"):
        NewsClient()

    with pytest.raises(ValueError, match="You must supply a method of authentication"):
        NewsClient(use_basic_auth=True)


def test_news_client_with_incomplete_credentials():
    with pytest.raises(
        ValueError, match="A corresponding secret_key must be supplied with the api_key"
    ):
        NewsClient(api_key="key")

    with pytest.raises(ValueError, match="You must supply a method of authentication"):
        NewsClient(secret_key="secret")


def test_get_news(reqmock, news_client: NewsClient):
    # Test single symbol request

    symbols = "AAPL"
    next_page_token = "MTcyNDAwMjIyNDAwMDAwMDAwMHw0MDQzMTg4MQ=="
    _next_page_token_in_url = urllib.parse.quote_plus(next_page_token)

    start = datetime(2022, 2, 1)
    _start_in_url = urllib.parse.quote_plus(
        start.replace(tzinfo=timezone.utc).isoformat()
    )
    reqmock.get(
        f"https://data.alpaca.markets/v1beta1/news?symbols={symbols}&start={_start_in_url}&page_token={_next_page_token_in_url}&limit=50",
        text="""
{
  "news": [
    {
      "author": "John",
      "content": "",
      "created_at": "2024-08-18T20:15:44Z",
      "headline": "headline",
      "id": 40432158,
      "images": [
        {
          "size": "large",
          "url": "https://"
        },
        {
          "size": "small",
          "url": "https://"
        },
        {
          "size": "thumb",
          "url": "https://"
        }
      ],
      "source": "source",
      "summary": "summary",
      "symbols": [
        "AAPL",
        "QCOM"
      ],
      "updated_at": "2024-08-18T20:15:44Z",
      "url": "https://"
    }
  ],
  "next_page_token": "MTczMDk3MTEwMTAwMDAwMDAwMHw0MTc5OTExNQ=="
}
        """,
    )

    reqmock.get(
        f"https://data.alpaca.markets/v1beta1/news?symbols={symbols}&start={_start_in_url}&page_token=MTczMDk3MTEwMTAwMDAwMDAwMHw0MTc5OTExNQ==&limit=50",
        text="""
{
  "news": [
    {
      "author": "Benzinga Newsdesk",
      "content": "",
      "created_at": "2024-11-07T09:16:41Z",
      "headline": "Piper Sandler Maintains Neutral on Clearwater Analytics Hldg, Raises Price Target to $28",
      "id": 41799100,
      "images": [],
      "source": "benzinga",
      "summary": "",
      "symbols": [
        "CWAN"
      ],
      "updated_at": "2024-11-07T09:16:41Z",
      "url": "https://www.benzinga.com/news/24/11/41799100/piper-sandler-maintains-neutral-on-clearwater-analytics-hldg-raises-price-target-to-28"
    }
  ],
  "next_page_token": null
}
        """,
    )
    request = NewsRequest(
        symbols=symbols,
        start=start,
        page_token=next_page_token,
    )
    newsset = news_client.get_news(request_params=request)

    assert isinstance(newsset, NewsSet)

    assert newsset["news"][0].id == 40432158
    assert newsset["news"][1].id == 41799100

    assert newsset.df.index.nlevels == 1
    index = newsset.df.index
    assert index.name == "id"
    assert index.tolist() == [40432158, 41799100]

    assert reqmock.call_count == 2


def test_news_set_dump_omits_unset_page_token():
    article = {
        "author": "John",
        "content": "",
        "created_at": "2024-08-18T20:15:44Z",
        "headline": "headline",
        "id": 40432158,
        "source": "source",
        "summary": "summary",
        "symbols": ["AAPL"],
        "updated_at": "2024-08-18T20:15:44Z",
        "url": "https://",
    }

    # A response without a page token must serialize like every other data set
    # (see BaseDataSet._serialize): the field is absent, not explicitly None.
    news_set = NewsSet({"news": [article]})
    assert "next_page_token" not in news_set.model_dump()

    # A token supplied by the API response is still serialized.
    paged = NewsSet({"news": [article], "next_page_token": "p1"})
    assert paged.model_dump()["next_page_token"] == "p1"

    # An explicit null token on the last page is also preserved.
    last_page = NewsSet({"news": [article], "next_page_token": None})
    dumped = last_page.model_dump()
    assert "next_page_token" in dumped
    assert dumped["next_page_token"] is None


def test_get_news_empty_df(reqmock, news_client: NewsClient):
    reqmock.get(
        "https://data.alpaca.markets/v1beta1/news?symbols=AAPL&limit=50",
        text='{"news": [], "next_page_token": null}',
    )
    newsset = news_client.get_news(request_params=NewsRequest(symbols="AAPL"))

    assert isinstance(newsset, NewsSet)
    assert newsset["news"] == []
    assert newsset.df.empty


def test_news_set_none_raw_data():
    newsset = NewsSet(None)

    assert newsset.data == {"news": []}
    assert newsset["news"] == []
    assert newsset.df.empty
    assert newsset.next_page_token is None
    assert "next_page_token" not in newsset.model_dump()


def test_news_set_null_news_list():
    newsset = NewsSet({"news": None})

    assert newsset.data == {"news": []}
    assert newsset["news"] == []
    assert newsset.df.empty
    assert newsset.next_page_token is None
    assert "next_page_token" not in newsset.model_dump()

    paged = NewsSet({"news": None, "next_page_token": "p1"})
    assert paged["news"] == []
    assert paged.next_page_token == "p1"
    assert paged.model_dump()["next_page_token"] == "p1"

    last_page = NewsSet({"news": None, "next_page_token": None})
    assert last_page["news"] == []
    dumped = last_page.model_dump()
    assert "next_page_token" in dumped
    assert dumped["next_page_token"] is None
