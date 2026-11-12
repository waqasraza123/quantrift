import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.errors import AppError

IMAGE_HOSTS = frozenset({"s3.tradingview.com", "i.imgur.com"})
SNAPSHOT_HOSTS = frozenset({"tradingview.com", "www.tradingview.com"})
SNAPSHOT_PATH = re.compile(r"/x/[A-Za-z0-9_-]{4,40}/?")


class SnapshotMetadata(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.image_url: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "meta" and attributes.get("property") == "og:image":
            self.image_url = attributes.get("content")


def validate_chart_url(value: str, *, image_only: bool = False) -> str:
    try:
        url = urlsplit(value)
        valid_origin = (
            url.scheme == "https"
            and url.port in {None, 443}
            and not url.username
            and not url.password
            and not url.fragment
        )
    except ValueError as exc:
        raise AppError(422, "invalid_chart_url", "Enter a valid HTTPS chart image link.") from exc
    is_image = url.hostname in IMAGE_HOSTS and url.path.lower().endswith((".png", ".jpg", ".jpeg"))
    is_snapshot = url.hostname in SNAPSHOT_HOSTS and SNAPSHOT_PATH.fullmatch(url.path) is not None
    if not valid_origin or not (is_image or (is_snapshot and not image_only)):
        raise AppError(
            422,
            "unsupported_chart_url",
            "Use a public TradingView snapshot link or an image from TradingView or Imgur. "
            "For other charts, upload or paste a screenshot.",
        )
    return value


async def read_remote_chart(value: str, max_bytes: int) -> bytes:
    value = validate_chart_url(value)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10, connect=4),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            if urlsplit(value).hostname in SNAPSHOT_HOSTS:
                html = await bounded_download(client, value, 1_048_576, "text/html")
                metadata = SnapshotMetadata()
                metadata.feed(html.decode("utf-8", errors="replace"))
                if metadata.image_url is None:
                    raise AppError(
                        422,
                        "chart_image_missing",
                        "This link has no public chart image. Upload a screenshot instead.",
                    )
                value = validate_chart_url(metadata.image_url, image_only=True)
            return await bounded_download(client, value, max_bytes, "image/")
    except httpx.HTTPError as exc:
        raise AppError(
            422,
            "chart_link_unavailable",
            "Could not load this public chart. Upload a screenshot instead.",
        ) from exc


async def bounded_download(
    client: httpx.AsyncClient,
    url: str,
    max_bytes: int,
    content_type: str,
) -> bytes:
    accept = "image/*" if content_type == "image/" else content_type
    for _ in range(4):
        async with client.stream("GET", url, headers={"accept": accept}) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if location:
                    url = validate_chart_url(
                        urljoin(url, location),
                        image_only=content_type == "image/",
                    )
                    continue
            if response.status_code != 200 or not response.headers.get(
                "content-type", ""
            ).startswith(content_type):
                raise AppError(
                    422,
                    "chart_link_unavailable",
                    "This link is not a public chart image. Upload a screenshot instead.",
                )
            result = bytearray()
            async for chunk in response.aiter_bytes():
                result.extend(chunk)
                if len(result) > max_bytes:
                    raise AppError(
                        413,
                        "chart_image_too_large",
                        "The chart image is too large. Upload a smaller screenshot.",
                    )
            return bytes(result)
    raise AppError(
        422, "chart_link_redirects", "This link redirects too often. Upload a screenshot."
    )
