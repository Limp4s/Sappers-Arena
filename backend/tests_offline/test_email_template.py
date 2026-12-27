"""Branded email rendering and Brevo payload tests; no real delivery."""
from html.parser import HTMLParser
from types import SimpleNamespace
import re
import pytest

from test_core_security import run
from backend.services import email_auth as mail
from backend.services.email_template import BRAND_IMAGE, MESSAGES, render_verification_email


class EmailReader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_digit = False
        self.digits = []
        self.images = []
        self.links = []
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "span" and values.get("class") == "sa-digit":
            self.in_digit = True
            assert not re.search(r"(?:^|;)\s*(opacity|visibility)\s*:", values["style"])
        if tag == "img":
            self.images.append(values.get("src"))
        if values.get("href"):
            self.links.append(values["href"])
        assert tag not in ("script", "iframe", "form")
    def handle_data(self, data):
        if self.in_digit:
            self.digits.append(data)
    def handle_endtag(self, tag):
        if tag == "span":
            self.in_digit = False


@pytest.mark.parametrize("purpose", tuple(MESSAGES))
def test_html_email_has_static_readable_digits_and_purpose(purpose):
    subject, html = render_verification_email("012345", purpose)
    parser = EmailReader()
    parser.feed(html)
    assert "".join(parser.digits) == "012345"
    assert parser.images == [BRAND_IMAGE]
    assert not parser.links
    assert "012345" not in subject and "012345" not in BRAND_IMAGE
    assert MESSAGES[purpose][0] in subject and MESSAGES[purpose][0] in html
    assert "Valid for 10 minutes" in html and "Never share this code" in html
    assert "prefers-reduced-motion" in html and "@keyframes sa-digit-drop" in html
    delays = re.findall(r"sa-digit-drop 0[.]42s ease-out ([0-9.]+)s both", html)
    assert len(delays) == 6 and list(map(float, delays)) == sorted(set(map(float, delays)))


@pytest.mark.parametrize("code", ["12345", "1234567", "<b>1</b>", "１２３４５６", None])
def test_invalid_code_cannot_be_rendered(code):
    with pytest.raises(ValueError):
        render_verification_email(code, "register")


def test_brevo_receives_html_only_and_no_recipient_or_key_in_body(monkeypatch):
    config = mail.EmailSettings("test-key-only", "sender@example.com", "dummy-secret-only-at-least-32-chars")
    observed = {}
    def respond(url, **kwargs):
        observed.update(url=url, **kwargs)
        return SimpleNamespace(status_code=201)
    monkeypatch.setattr(mail.requests, "post", respond)
    assert run(mail.send_code(config, "recipient@example.test", "234567", "change_password"))
    payload = observed["json"]
    assert set(payload) == {"sender", "to", "subject", "htmlContent"}
    assert payload["to"] == [{"email": "recipient@example.test"}]
    assert "recipient@example.test" not in payload["htmlContent"]
    assert config.api_key not in payload["htmlContent"] and "234567" not in payload["subject"]
    assert observed["url"] == mail.BREVO_URL and observed["allow_redirects"] is False
