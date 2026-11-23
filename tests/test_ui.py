"""Browser tests for static/index.html and static/reveal.html.

The tests start the Flask app on a free port and drive it with Playwright.
"""

import threading
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from playwright.sync_api import Page, expect
from werkzeug.serving import make_server

from app import app

NAMES = ["Alice", "Bob", "Carol", "Dave"]


@pytest.fixture(scope="session")
def base_url():
    server = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def add(page: Page, *names):
    for name in names:
        page.fill("#name", name)
        page.click("#add-form button[type=submit]")


def draw(page: Page, names=NAMES):
    """Add the names, draw, and return the private links."""
    page.goto("/")
    add(page, *names)
    page.click("#draw")
    expect(page.locator("#results")).to_be_visible()
    return page.locator("#links input").evaluate_all("els => els.map(e => e.value)")


# index.html


def test_index_starts_empty_with_draw_disabled(page: Page):
    page.goto("/")
    expect(page.locator("#people li")).to_have_count(0)
    expect(page.locator("#hint")).to_be_visible()
    expect(page.locator("#draw")).to_be_disabled()
    expect(page.locator("#results")).to_be_hidden()


def test_add_puts_name_on_list_and_clears_input(page: Page):
    page.goto("/")
    add(page, "  Alice  ")
    expect(page.locator("#people li span")).to_have_text(["Alice"])
    expect(page.locator("#name")).to_have_value("")
    expect(page.locator("#name")).to_be_focused()


def test_draw_enables_at_three_people(page: Page):
    page.goto("/")
    add(page, "Alice", "Bob")
    expect(page.locator("#draw")).to_be_disabled()
    add(page, "Carol")
    expect(page.locator("#draw")).to_be_enabled()
    expect(page.locator("#hint")).to_be_hidden()


def test_blank_name_is_not_added(page: Page):
    page.goto("/")
    add(page, "   ")
    expect(page.locator("#people li")).to_have_count(0)


def test_duplicate_name_shows_error(page: Page):
    page.goto("/")
    add(page, "Alice", "alice")
    expect(page.locator("#people li")).to_have_count(1)
    expect(page.locator("#error")).to_have_text('"alice" is already on the list.')


def test_error_clears_on_next_add(page: Page):
    page.goto("/")
    add(page, "Alice", "Alice")
    expect(page.locator("#error")).to_be_visible()
    add(page, "Bob")
    expect(page.locator("#error")).to_be_hidden()


def test_remove_takes_the_name_off_the_list(page: Page):
    page.goto("/")
    add(page, "Alice", "Bob", "Carol")
    page.click("button[aria-label='Remove Bob']")
    expect(page.locator("#people li span")).to_have_text(["Alice", "Carol"])
    expect(page.locator("#draw")).to_be_disabled()


def test_names_are_shown_as_text_not_html(page: Page):
    page.goto("/")
    add(page, "<b>Mallory</b>")
    expect(page.locator("#people li span")).to_have_text(["<b>Mallory</b>"])
    expect(page.locator("#people b")).to_have_count(0)


def test_draw_shows_one_link_per_person(page: Page):
    urls = draw(page)
    expect(page.locator("#links .who")).to_have_text(NAMES)
    assert len(urls) == len(NAMES)
    for name, url in zip(NAMES, urls):
        parsed = urlparse(url)
        q = parse_qs(parsed.query)
        assert parsed.path == "/reveal.html"
        assert q["participant"] == [name]
        assert q["data"][0] and q["key"][0]


def test_draw_server_error_shows_message(page: Page):
    page.route("**/assign-secret-santa*", lambda r: r.fulfill(status=500, body=""))
    page.goto("/")
    add(page, "Alice", "Bob", "Carol")
    page.click("#draw")
    expect(page.locator("#error")).to_have_text("The draw failed: Server error 500")
    expect(page.locator("#results")).to_be_hidden()
    expect(page.locator("#draw")).to_be_enabled()


def test_copy_puts_link_on_clipboard(page: Page, context):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    urls = draw(page)
    button = page.locator("#links .copy").first
    button.click()
    expect(button).to_have_text("Copied")
    assert page.evaluate("navigator.clipboard.readText()") == urls[0]


def test_copy_all_puts_every_link_on_clipboard(page: Page, context):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    urls = draw(page)
    page.click("#copy-all")
    expected = "\n".join(f"{n}: {u}" for n, u in zip(NAMES, urls))
    assert page.evaluate("navigator.clipboard.readText()") == expected


# reveal.html


def unwrap(page: Page, url):
    page.goto(url)
    page.click("#open")
    expect(page.locator("#answer")).to_be_visible()
    return page.locator("#assignee").text_content()


def test_reveal_greets_the_participant(page: Page):
    url = draw(page)[0]
    page.goto(url)
    expect(page.locator("#greeting")).to_have_text("Hi Alice, your assignment is ready.")
    expect(page.locator("#answer")).to_be_hidden()


def test_reveal_links_give_a_valid_derangement(page: Page):
    urls = draw(page)
    assignees = {name: unwrap(page, url) for name, url in zip(NAMES, urls)}
    assert sorted(assignees.values()) == sorted(NAMES)
    assert all(p != a for p, a in assignees.items())


def test_unwrap_hides_the_button(page: Page):
    unwrap(page, draw(page)[0])
    expect(page.locator("#open")).to_be_hidden()


def test_reveal_with_bad_key_shows_error(page: Page):
    first, second = draw(page)[:2]
    q = {k: v[0] for k, v in parse_qs(urlparse(first).query).items()}
    q["key"] = parse_qs(urlparse(second).query)["key"][0]
    page.goto(f"/reveal.html?{urlencode(q)}")
    page.click("#open")
    expect(page.locator("#error")).to_have_text(
        "This link is not valid. Ask the organizer for a new link."
    )
    expect(page.locator("#answer")).to_be_hidden()


def test_reveal_without_params_shows_default_greeting_and_error(page: Page):
    page.goto("/reveal.html")
    expect(page.locator("#greeting")).to_have_text("Your Secret Santa assignment is ready.")
    page.click("#open")
    expect(page.locator("#error")).to_be_visible()
