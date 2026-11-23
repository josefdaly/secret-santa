import re
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet, InvalidToken

from app import app


@pytest.fixture
def client():
    return app.test_client()


def draw(client, names):
    """Call the assign view and return a list of (participant, data, key)."""
    qs = "&".join(f"p={n}" for n in names)
    res = client.get(f"/assign-secret-santa?{qs}")
    assert res.status_code == 200
    hrefs = re.findall(r"href='([^']*)'", res.get_data(as_text=True))
    links = []
    for href in hrefs:
        q = parse_qs(urlparse(href).query)
        links.append((q["participant"][0], q["data"][0], q["key"][0]))
    return links


def decrypt(data, key):
    return Fernet(key.encode()).decrypt(data.encode()).decode()


NAMES = ["Alice", "Bob", "Carol", "Dave", "Eve"]


def test_assign_gives_one_link_per_participant(client):
    links = draw(client, NAMES)
    assert sorted(p for p, _, _ in links) == sorted(NAMES)


def test_assign_links_point_to_reveal(client):
    res = client.get("/assign-secret-santa?p=Alice&p=Bob&p=Carol")
    hrefs = re.findall(r"href='([^']*)'", res.get_data(as_text=True))
    assert all(urlparse(h).path == "reveal" for h in hrefs)



@pytest.mark.parametrize("run", range(25))
def test_assign_is_a_valid_derangement(client, run):
    links = draw(client, NAMES)
    assignees = {p: decrypt(d, k) for p, d, k in links}
    # Each person gets exactly one person, and no one gets themselves.
    assert sorted(assignees.values()) == sorted(NAMES)
    assert all(p != a for p, a in assignees.items())


def test_assign_uses_a_new_key_for_each_link(client):
    keys = [k for _, _, k in draw(client, NAMES)]
    assert len(set(keys)) == len(keys)


def test_assign_data_does_not_contain_the_assignee_in_plain_text(client):
    for _, data, _ in draw(client, NAMES):
        assert not any(n in data for n in NAMES)


def test_assign_key_does_not_decrypt_other_links(client):
    links = draw(client, ["Alice", "Bob", "Carol"])
    (_, data_a, _), (_, _, key_b) = links[0], links[1]
    with pytest.raises(InvalidToken):
        decrypt(data_a, key_b)


def test_reveal_returns_the_assignee(client):
    key = Fernet.generate_key()
    data = Fernet(key).encrypt(b"Bob").decode()
    res = client.get("/reveal", query_string={"data": data, "key": key.decode()})
    assert res.status_code == 200
    assert res.get_data(as_text=True) == "Your Secret Santa assignment is: Bob"


def test_reveal_round_trip_with_assign_links(client):
    for participant, data, key in draw(client, NAMES):
        res = client.get("/reveal", query_string={"data": data, "key": key})
        assignee = res.get_data(as_text=True).removeprefix(
            "Your Secret Santa assignment is: "
        )
        assert assignee in NAMES
        assert assignee != participant


def test_reveal_with_wrong_key_fails(client):
    data = Fernet(Fernet.generate_key()).encrypt(b"Bob").decode()
    wrong = Fernet.generate_key().decode()
    res = client.get("/reveal", query_string={"data": data, "key": wrong})
    assert res.status_code == 500


def test_reveal_with_tampered_data_fails(client):
    key = Fernet.generate_key()
    data = Fernet(key).encrypt(b"Bob").decode()
    tampered = data[:-4] + ("AAAA" if not data.endswith("AAAA") else "BBBB")
    res = client.get("/reveal", query_string={"data": tampered, "key": key.decode()})
    assert res.status_code == 500


def test_reveal_without_params_fails(client):
    assert client.get("/reveal").status_code == 500


def test_assign_shows_the_key_for_each_link(client):
    res = client.get("/assign-secret-santa?p=Alice&p=Bob&p=Carol")
    body = res.get_data(as_text=True)
    keys = re.findall(r"unique hash: ([^<]*)<br>", body)
    hrefs = re.findall(r"href='([^']*)'", body)
    assert keys == [parse_qs(urlparse(h).query)["key"][0] for h in hrefs]
