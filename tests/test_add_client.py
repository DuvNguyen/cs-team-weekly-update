import json
import pytest

import pipeline
from tests.test_clients_api import api, clients, save          # noqa: F401  (api is a fixture)


def add(api, **row):
    return api.post("/api/clients", json={"name": "Gamma", "property": "sc-domain:gamma.test", **row})


def test_adding_a_client_appends_it_and_keeps_the_others(api):
    c, _ = api
    r = add(c, category=" Retail ", contact=" Gia ")
    assert r.status_code == 200
    assert r.json() == {"name": "Gamma", "property": "sc-domain:gamma.test", "category": "Retail", "contact": "Gia"}
    assert [x["name"] for x in clients(c)] == ["Benjamin Sharvell", "Beta", "Gamma"]


@pytest.mark.parametrize("row", [{"name": " beta "}, {"name": "  "}, {"name": "A/B"}, {"property": "gamma.test"},
                                 {"property": ""}, {"contact": "x" * 61}])
def test_a_bad_or_duplicate_client_is_refused_and_nothing_changes(api, row):
    c, cfg = api
    before = cfg.read_text()
    assert add(c, **row).status_code == 400
    assert cfg.read_text() == before


def test_saving_an_old_list_keeps_a_client_added_since(api):
    c, _ = api
    old = clients(c)
    add(c)
    save(c, old)
    assert [x["name"] for x in clients(c)] == ["Benjamin Sharvell", "Beta", "Gamma"]


def test_saving_keeps_settings_the_page_does_not_show(api):
    c, cfg = api
    data = json.loads(cfg.read_text())
    data["clients"][1]["sheet_key"] = "Beta Co"
    cfg.write_text(json.dumps(data))
    save(c, clients(c))
    assert json.loads(cfg.read_text())["clients"][1]["sheet_key"] == "Beta Co"


def test_the_options_give_the_websites_and_the_names_on_the_newest_tab(api):
    c, _ = api
    body = c.get("/api/clients/options").json()
    assert body["sites"] and body["tab"] == "12/10-23/10"
    assert "Beta" in body["sheet_names"] and body["sites_error"] == "" and body["sheet_error"] == ""


def test_a_sheet_that_cannot_be_read_still_gives_the_websites(api, monkeypatch):
    c, _ = api

    def broken(email=None):
        raise RuntimeError("no access to sheet")

    monkeypatch.setattr(pipeline, "list_tabs", broken)
    body = c.get("/api/clients/options").json()
    assert body["sites"] and body["sheet_names"] is None and "no access" in body["sheet_error"]
