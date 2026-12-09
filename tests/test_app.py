import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'test.db'}", backup=False)
    with TestClient(app, base_url="http://localhost") as c:
        yield c


def _id_from(response, prefix):
    return int(response.headers["location"].removeprefix(prefix))


def test_full_flow(client):
    assert client.get("/").status_code == 200

    assert client.post("/people", data={"name": "Me"}, follow_redirects=False).status_code == 303
    client.post("/people", data={"name": "Partner"})
    assert client.post("/people", data={"name": "Me"}).status_code == 400  # duplicate

    r = client.post(
        "/pots/new",
        data={
            "name": "Saver",
            "kind": "savings",
            "owner": ["1", "2"],
            "opening": "1,000",
            "opening_at": "2026-01-01T09:00",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    saver = _id_from(r, "/pots/")
    r = client.post(
        "/pots/new",
        data={"name": "ISA", "kind": "investment", "owner": "1"},
        follow_redirects=False,
    )
    isa = _id_from(r, "/pots/")

    # Batch log: blank boxes are skipped.
    r = client.post(
        "/updates/new",
        data={"recorded_at": "2026-02-01T09:00", f"bal_{saver}": "1500", f"bal_{isa}": ""},
        follow_redirects=False,
    )
    assert r.headers["location"] == "/updates/new?saved=1"
    client.post("/updates/new", data={"recorded_at": "2026-02-01T10:00", f"bal_{isa}": "10000"})

    r = client.post(
        "/goals/new",
        data={
            "name": "House",
            "target": "20000",
            "start_date": "2026-01-01",
            "target_date": "2028-01-01",
            "pot": [str(saver), str(isa)],
        },
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    house = _id_from(r, "/goals/")

    # The ISA also funds a small goal: it's filled first and the rest goes to the house.
    r = client.post(
        "/goals/new",
        data={"name": "Retire", "target": "1000", "start_date": "2026-01-01", "pot": str(isa)},
        follow_redirects=False,
    )
    assert r.status_code == 303
    retire = _id_from(r, "/goals/")

    page = client.get(f"/goals/{house}")
    assert page.status_code == 200
    assert "£10,500" in page.text  # 1,500 saver + 9,000 of the ISA
    assert "1 other goal" in page.text
    assert 'id="goal-chart"' in page.text
    assert "Reached" in client.get(f"/goals/{retire}").text

    dash = client.get("/")
    assert "House" in dash.text and "Retire" in dash.text and "£11,500" in dash.text

    pot_page = client.get(f"/pots/{isa}")
    assert pot_page.status_code == 200
    assert "£9,000.00" in pot_page.text and "£1,000.00" in pot_page.text
    assert "90%" in pot_page.text and "10%" in pot_page.text

    # Unlinking the ISA from the house goal hands Retire only what it needs.
    r = client.post(
        f"/goals/{house}/edit",
        data={"name": "House", "target": "20000", "start_date": "2026-01-01", "pot": str(saver)},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "£9,000 not needed by any goal" in client.get(f"/pots/{isa}").text

    csv = client.get("/export/updates.csv")
    assert csv.status_code == 200
    assert csv.text.count("\n") == 4  # header + 3 updates


def test_edit_and_soft_delete_update(client):
    r = client.post(
        "/pots/new",
        data={"name": "Saver", "kind": "savings", "opening": "100"},
        follow_redirects=False,
    )
    pot = _id_from(r, "/pots/")
    client.post(f"/pots/{pot}/updates", data={"balance": "200", "recorded_at": "2026-01-05T10:00"})
    page = client.get(f"/pots/{pot}")
    assert "£200.00" in page.text

    edit = client.get("/updates/2/edit")
    assert edit.status_code == 200
    client.post(
        "/updates/2/edit",
        data={"balance": "250", "recorded_at": "2026-01-05T10:00", "note": "fixed typo"},
    )
    assert "fixed typo" in client.get(f"/pots/{pot}").text
    # The edit is a new entry (3); the old one (2) is kept but hidden.
    assert client.get("/updates/2/edit").status_code == 404

    client.post("/updates/3/delete")
    assert "£250.00" not in client.get(f"/pots/{pot}").text
    assert client.get("/updates/3/edit").status_code == 404


def test_edits_keep_history(client):
    import sqlite3

    r = client.post(
        "/pots/new",
        data={"name": "Saver", "kind": "savings", "opening": "100"},
        follow_redirects=False,
    )
    pot = _id_from(r, "/pots/")
    client.post(f"/pots/{pot}/updates", data={"balance": "1200", "recorded_at": "2026-01-05T10:00"})
    first = client.get("/updates/2/edit").text
    assert "Earlier versions" not in first

    r = client.post(
        "/updates/2/edit",
        data={"balance": "12000", "recorded_at": "2026-01-05T10:00", "note": "oops"},
        follow_redirects=False,
    )
    assert r.headers["location"] == f"/pots/{pot}"
    client.post("/updates/3/edit", data={"balance": "1250", "recorded_at": "2026-01-05T10:00"})

    page = client.get(f"/pots/{pot}").text
    assert "£1,250.00" in page and "£12,000.00" not in page and ">edited<" in page
    edit = client.get("/updates/4/edit").text
    assert "Earlier versions" in edit and "last edited" in edit
    assert edit.index("£12,000.00") < edit.index("£1,200.00")  # newest first

    # Saving without changing anything doesn't make another version.
    client.post("/updates/4/edit", data={"balance": "1250", "recorded_at": "2026-01-05T10:00"})
    assert client.get("/updates/4/edit").status_code == 200

    # Only the current version is exported.
    csv = client.get("/export/updates.csv").text
    assert "1250.00" in csv and "12000.00" not in csv and "1200.00" not in csv

    db = client.app.state.SessionLocal.kw["bind"].url.database
    con = sqlite3.connect(db)
    rows = con.execute(
        "select id, balance_pence, replaces_id, deleted_at is not null from pot_updates"
    ).fetchall()
    assert rows == [
        (1, 10000, None, 0),
        (2, 120000, None, 1),
        (3, 1200000, 2, 1),
        (4, 125000, 3, 0),
    ]


def test_priority_decides_who_is_filled_first(client):
    r = client.post(
        "/pots/new",
        data={"name": "Saver", "kind": "savings", "opening": "8000"},
        follow_redirects=False,
    )
    saver = _id_from(r, "/pots/")
    base = {"start_date": "2026-01-01", "pot": str(saver)}
    r = client.post(
        "/goals/new",
        data={**base, "name": "Holiday", "target": "3000", "priority": "3"},
        follow_redirects=False,
    )
    holiday = _id_from(r, "/goals/")
    r = client.post(
        "/goals/new",
        data={**base, "name": "Emergency", "target": "10000", "priority": "1"},
        follow_redirects=False,
    )
    emergency = _id_from(r, "/goals/")
    assert "£8,000" in client.get(f"/goals/{emergency}").text
    assert "Nice to have" in client.get(f"/goals/{holiday}").text
    pot_page = client.get(f"/pots/{saver}").text
    assert pot_page.index("Emergency") < pot_page.index("Holiday")  # listed by priority
    r = client.post("/goals/new", data={**base, "name": "X", "target": "1", "priority": "9"})
    assert r.status_code == 400 and "Choose a priority" in r.text


def test_validation_errors(client):
    r = client.post("/pots/new", data={"name": "", "kind": "nope"})
    assert r.status_code == 400 and "Name is required" in r.text
    r = client.post("/pots/new", data={"name": "P", "kind": "savings"}, follow_redirects=False)
    pot = _id_from(r, "/pots/")
    future = (dt.datetime.now() + dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    r = client.post(f"/pots/{pot}/updates", data={"balance": "abc", "recorded_at": future})
    assert r.status_code == 400 and "valid amount" in r.text and "future" in r.text
    r = client.post(
        "/goals/new",
        data={"name": "G", "target": "0", "start_date": "2026-02-01", "target_date": "2026-01-01"},
    )
    assert r.status_code == 400 and "more than £0" in r.text and "after the start" in r.text
    assert client.post("/updates/new", data={}).status_code == 400


def test_demo_seed(tmp_path):
    from app.seed import create_demo_db

    url = create_demo_db(tmp_path / "demo.db")
    with TestClient(create_app(url, backup=False), base_url="http://localhost") as c:
        dash = c.get("/")
        assert dash.status_code == 200 and "House deposit" in dash.text
        for goal_id in range(1, 5):
            assert c.get(f"/goals/{goal_id}").status_code == 200
        for pot_id in range(1, 7):
            assert c.get(f"/pots/{pot_id}").status_code == 200
        for debt_id in (1, 2):
            assert c.get(f"/debts/{debt_id}").status_code == 200
        assert "Credit card" in dash.text and "Car loan" in dash.text
        assert c.get("/debts").status_code == 200
        assert c.get("/updates/new").status_code == 200
        assert c.get("/pots").status_code == 200
        assert c.get("/people").status_code == 200


def test_pots_page_is_sectioned_by_type(client):
    for name, kind, provider in [
        ("Holiday", "monzo_pot", "Monzo"),
        ("Easy access", "savings", "Tandem"),
        ("Cash ISA", "isa", "Plum"),
        ("GIA", "investment", "Trading 212"),
        ("SIPP", "pension", "AJ Bell"),
    ]:
        client.post("/pots/new", data={"name": name, "kind": kind, "provider": provider})
    page = client.get("/pots").text
    assert "Accounts that hold money" not in page
    m, s, isa, i, p = (
        page.index(t)
        for t in (
            "Monzo saving pots",
            "Savings accounts",
            "ISAs",
            "Investment accounts",
            "Pensions",
        )
    )
    assert m < page.index("Holiday") < s < page.index("Easy access") < isa
    assert isa < page.index("Cash ISA") < i < page.index("GIA") < p < page.index("SIPP")
    for slot in (8, 6, 7, 1, 2):
        assert f"pot-card--slot-{slot}" in page
    assert page.index("Easy access") < page.index("Tandem")  # provider sits top right
    assert 'value="monzo_pot" selected' in client.get("/pots/new?kind=monzo_pot").text
    assert 'value="pension" selected' in client.get("/pots/new?kind=pension").text


def test_net_worth_split_includes_isa_and_pension():
    from app.models import Pot
    from app.services.views import PotSummary, balance_by_kind

    def summary(kind, pence):
        return PotSummary(Pot(name=kind, kind=kind), [], pence, None, None)

    split = balance_by_kind([summary("savings", 100), summary("isa", 300), summary("pension", 600)])
    assert [(s["label"], s["share_label"]) for s in split] == [
        ("Savings accounts", "10%"),
        ("ISAs", "30%"),
        ("Pensions", "60%"),
    ]


def test_pot_type_migration(tmp_path):
    import sqlite3

    from alembic import command
    from alembic.config import Config

    from app.db import MIGRATIONS_DIR, make_engine, run_migrations

    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0003")
        conn.exec_driver_sql(
            "INSERT INTO pots (name, kind, provider, archived, created_at) VALUES "
            "('a', 'savings', ' monzo ', 0, '2026-01-01'),"
            "('b', 'savings', 'Tandem', 0, '2026-01-01'),"
            "('c', 'pension', 'X', 0, '2026-01-01'), ('d', 'cash', NULL, 0, '2026-01-01')"
        )
    run_migrations(engine)
    con = sqlite3.connect(tmp_path / "old.db")
    kinds = dict(con.execute("select name, kind from pots"))
    assert kinds == {"a": "monzo_pot", "b": "savings", "c": "investment", "d": "savings"}


def _debt_setup(client):
    """A £3,000 card, with a pot holding £1,000 set aside for it that also funds a goal."""
    pot = _id_from(
        client.post(
            "/pots/new",
            data={
                "name": "Card pot",
                "kind": "monzo_pot",
                "opening": "1000",
                "opening_at": "2026-01-01T09:00",
            },
            follow_redirects=False,
        ),
        "/pots/",
    )
    goal = _id_from(
        client.post(
            "/goals/new",
            data={
                "name": "Treat",
                "target": "5000",
                "priority": "1",
                "pot": str(pot),
                "start_date": "2026-01-01",
            },
            follow_redirects=False,
        ),
        "/goals/",
    )
    r = client.post(
        "/debts/new",
        data={
            "name": "Card",
            "kind": "credit_card",
            "pot": str(pot),
            "opening": "3000",
            "opening_at": "2026-01-01T09:00",
            "ends_on": "2099-01-01",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    return pot, goal, _id_from(r, "/debts/")


def test_debt_reserves_its_pot_and_lowers_net_worth(client):
    pot, goal, debt = _debt_setup(client)
    dash = client.get("/").text
    assert "−£2,000" in dash or "-£2,000" in dash  # net worth: £1,000 in pots − £3,000 owed
    assert "£1,000 in pots − £3,000 owed on debts" in dash
    detail = client.get(f"/debts/{debt}").text
    assert "£2,000" in detail  # true debt
    # The goal can't count money set aside for the debt.
    assert "£0" in client.get(f"/goals/{goal}").text
    assert "Covers Card" in client.get("/pots").text
    assert "Set aside for" in client.get(f"/pots/{pot}").text

    # Once the pot holds more than is owed, the rest flows to the goal.
    client.post(
        "/updates/new",
        data={"recorded_at": "2026-02-01T09:00", f"bal_{pot}": "4000", f"debt_{debt}": "2500"},
    )
    goal_page = client.get(f"/goals/{goal}").text
    assert "£1,500" in goal_page
    assert "Covered by savings" in client.get(f"/debts/{debt}").text


def test_debt_validation(client):
    pot, _, debt = _debt_setup(client)
    r = client.post("/debts/new", data={"name": "Card", "kind": "credit_card"})
    assert r.status_code == 400 and "already a debt called" in r.text
    r = client.post("/debts/new", data={"name": "Other", "kind": "loan", "pot": str(pot)})
    assert r.status_code == 400 and "already set aside for Card" in r.text
    r = client.post(
        "/debts/new",
        data={"name": "Neg", "kind": "loan", "opening": "-5", "opening_at": "2026-01-01T09:00"},
    )
    assert r.status_code == 400 and "positive amount" in r.text
    # Editing the debt keeps its own pot without complaint.
    r = client.post(
        f"/debts/{debt}/edit",
        data={"name": "Card", "kind": "credit_card", "pot": str(pot)},
        follow_redirects=False,
    )
    assert r.status_code == 303


def test_debt_updates_edit_and_delete(client):
    _, _, debt = _debt_setup(client)
    r = client.post(
        f"/debts/{debt}/updates",
        data={"balance": "2800", "recorded_at": "2026-02-01T09:00"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "£2,800.00" in client.get(f"/debts/{debt}").text
    assert client.get("/debt-updates/2/edit").status_code == 200
    client.post("/debt-updates/2/edit", data={"balance": "2700", "recorded_at": "2026-02-01T09:00"})
    assert "£2,700.00" in client.get(f"/debts/{debt}").text
    edit = client.get("/debt-updates/3/edit").text
    assert "Earlier versions" in edit and "£2,800.00" in edit
    client.post("/debt-updates/3/delete")
    assert "£2,700.00" not in client.get(f"/debts/{debt}").text
    assert client.get("/debt-updates/3/edit").status_code == 404
    csv = client.get("/export/updates.csv").text
    assert "Debt,Card,Credit card" in csv


# ---------------------------------------------------------------- cross-site protection


def test_post_from_another_site_is_blocked(client):
    r = client.post("/people", data={"name": "Mallory"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post(
        "/people", data={"name": "Mallory"}, headers={"Referer": "https://evil.example/page"}
    )
    assert r.status_code == 403
    r = client.post("/people", data={"name": "Mallory"}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    r = client.post("/people", data={"name": "Mallory"}, headers={"Origin": "null"})
    assert r.status_code == 403
    assert "Mallory" not in client.get("/people").text


def test_post_from_own_pages_is_allowed(client):
    r = client.post(
        "/people",
        data={"name": "Me"},
        headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    r = client.post(
        "/people",
        data={"name": "Partner"},
        headers={"Referer": "http://localhost/people"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    # No Origin or Referer at all: not a browser page, so allowed.
    assert client.post("/people", data={"name": "Third"}, follow_redirects=False).status_code == 303


def test_unknown_host_is_rejected(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'test.db'}", backup=False)
    with TestClient(app, base_url="http://rebind.example") as c:
        assert c.get("/").status_code == 400
    extra = create_app(
        f"sqlite:///{tmp_path / 'test.db'}", backup=False, allowed_hosts=["mypc.local"]
    )
    with TestClient(extra, base_url="http://mypc.local:8000") as c:
        assert c.get("/").status_code == 200


def test_update_history_migration(tmp_path):
    import sqlite3

    from alembic import command
    from alembic.config import Config

    from app.db import MIGRATIONS_DIR, make_engine, run_migrations

    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0005")
        conn.exec_driver_sql(
            "INSERT INTO pots (name, kind, archived, created_at) "
            "VALUES ('a', 'savings', 0, '2026-01-01')"
        )
        conn.exec_driver_sql(
            "INSERT INTO pot_updates (pot_id, balance_pence, recorded_at, created_at) "
            "VALUES (1, 500, '2026-01-01 09:00:00', '2026-01-01 09:00:00')"
        )
    run_migrations(engine)
    engine.dispose()
    con = sqlite3.connect(tmp_path / "old.db")
    assert con.execute("select balance_pence, replaces_id from pot_updates").fetchall() == [
        (500, None)
    ]
    for table in ("pot_updates", "debt_updates"):
        assert "replaces_id" in [r[1] for r in con.execute(f"pragma table_info({table})")]


# ---------------------------------------------------------------- logging balances


def test_unusual_balances_need_confirming(client):
    r = client.post(
        "/pots/new",
        data={
            "name": "Saver",
            "kind": "savings",
            "opening": "1200",
            "opening_at": "2026-01-01T09:00",
        },
        follow_redirects=False,
    )
    pot = _id_from(r, "/pots/")
    debt = _id_from(
        client.post(
            "/debts/new", data={"name": "Card", "kind": "credit_card"}, follow_redirects=False
        ),
        "/debts/",
    )
    client.post(
        f"/debts/{debt}/updates", data={"balance": "500", "recorded_at": "2026-01-01T09:00"}
    )

    page = client.get("/updates/new").text
    assert 'data-last="120000"' in page and "data-same" in page and "/static/log.js" in page

    form = {"recorded_at": "2026-02-01T09:00", f"bal_{pot}": "12000", f"debt_{debt}": "0"}
    r = client.post("/updates/new", data=form)
    assert r.status_code == 400
    assert "is 10× the last balance of £1,200.00" in r.text
    assert "1 balance looks unusual" in r.text  # the debt going to £0 is fine
    assert 'value="12000"' in r.text  # what was typed is kept
    assert "£12,000.00" not in client.get(f"/pots/{pot}").text  # nothing saved yet

    r = client.post("/updates/new", data={**form, "confirm_unusual": "1"}, follow_redirects=False)
    assert r.headers["location"] == "/updates/new?saved=2"
    assert "£12,000.00" in client.get(f"/pots/{pot}").text

    # A normal change saves straight away.
    r = client.post(
        "/updates/new",
        data={"recorded_at": "2026-02-02T09:00", f"bal_{pot}": "12100"},
        follow_redirects=False,
    )
    assert r.status_code == 303


def test_dashboard_reminds_about_stale_balances(client):
    old = (dt.datetime.now() - dt.timedelta(days=40)).strftime("%Y-%m-%dT%H:%M")
    client.post(
        "/pots/new", data={"name": "Old pot", "kind": "savings", "opening": "10", "opening_at": old}
    )
    client.post("/pots/new", data={"name": "Fresh pot", "kind": "savings", "opening": "10"})
    client.post("/debts/new", data={"name": "Card", "kind": "credit_card"})
    page = client.get("/").text
    assert "Time to log balances" in page
    assert "1 pot and 1 debt" in page and "(Old pot, Card)" in page

    client.post("/updates/new", data={"bal_1": "10", "debt_1": "100"})
    assert "Time to log balances" not in client.get("/").text


def test_goals_and_debts_are_added_from_their_own_pages(client):
    client.post("/pots/new", data={"name": "Saver", "kind": "savings", "opening": "100"})
    client.post("/goals/new", data={"name": "Car", "target": "500", "start_date": "2026-01-01"})
    dash = client.get("/").text
    assert "Car" in dash
    assert "/goals/new" not in dash and "/debts/new" not in dash

    page = client.get("/goals").text
    assert "Car" in page and 'href="/goals/new"' in page

    r = client.post("/goals/1/archive", follow_redirects=False)
    assert r.headers["location"] == "/goals"
    assert "Archived goals" in client.get("/goals").text
    assert "Archived goals" not in client.get("/pots").text


def test_provider_logos(client):
    from app.web import provider_logo

    assert provider_logo("Monzo") == "/static/logos/banks/monzo.svg"
    assert provider_logo("Trading 212") == "/static/logos/banks/trading212.png"
    assert provider_logo("tandem") == "/static/logos/banks/tandem.png"
    assert provider_logo("Scottish Widows") == "/static/logos/banks/scottishwidows.png"
    for name in ("M&S", "M&S Bank", "Marks & Spencer", "marks and spencer"):
        assert provider_logo(name) == "/static/logos/banks/msbank.png"
    assert provider_logo("Bank of Nowhere") is None and provider_logo(None) is None

    client.post("/debts/new", data={"name": "Card", "kind": "credit_card", "lender": "M&S Bank"})
    assert 'src="/static/logos/banks/msbank.png"' in client.get("/debts").text
    assert 'src="/static/logos/banks/msbank.png"' in client.get("/debts/1").text

    client.post("/pots/new", data={"name": "Holiday", "kind": "monzo_pot", "provider": "Monzo"})
    client.post("/pots/new", data={"name": "Other", "kind": "savings", "provider": "Plum"})
    page = client.get("/pots").text
    assert 'src="/static/logos/banks/monzo.svg" width="24" height="24" alt="Monzo"' in page
    assert 'src="/static/logos/banks/plum.png" width="24" height="24" alt="Plum"' in page
    assert client.get("/static/logos/banks/trading212.png").status_code == 200


def test_debt_tile_has_logo_and_no_needs_data_badge(client):
    client.post("/debts/new", data={"name": "Card", "kind": "credit_card", "lender": "M&S Bank"})
    tiles = client.get("/debts").text
    assert '<img class="provider-logo" src="/static/logos/banks/msbank.png"' in tiles
    assert "Needs more updates" not in tiles
    assert "Needs more updates" in client.get("/debts/1").text  # still on the debt's own page


def test_debt_starting_amount_end_date_and_tile(client):
    client.post("/pots/new", data={"name": "Fund", "kind": "monzo_pot", "opening": "500"})
    r = client.post(
        "/debts/new",
        data={
            "name": "Loan",
            "kind": "loan",
            "original": "10000",
            "started_on": "2024-01-01",
            "ends_on": "2099-01-01",
            "opening": "6000",
            "pot": "1",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    tiles = client.get("/debts").text
    assert "Balance" in tiles and "True debt" in tiles
    assert "£6,000" in tiles and "£5,500" in tiles  # owed, and owed minus the £500 set aside
    assert "Started at £10,000 in Jan 2024" in tiles
    assert "45% cleared" in tiles  # 1 - 5,500 / 10,000
    assert "Ends 1 Jan 2099" in tiles

    page = client.get("/debts/1").text
    assert "since it started at £10,000 on 1 Jan 2024: £4,000 paid off so far" in page
    assert "Needed to clear by the end date" in page
    assert '"start": [["2024-01-01", 1000000]' in page

    # Editing keeps them, and they can be cleared again.
    edit = client.get("/debts/1/edit").text
    assert (
        'value="10000.00"' in edit and 'value="2024-01-01"' in edit and 'value="2099-01-01"' in edit
    )
    client.post("/debts/1/edit", data={"name": "Loan", "kind": "loan", "pot": "1"})
    page = client.get("/debts/1").text
    assert "since its highest point" in page and "Ends 1 Jan 2099" not in page


def test_debt_start_and_end_dates_are_checked(client):
    r = client.post(
        "/debts/new",
        data={
            "name": "Loan",
            "kind": "loan",
            "original": "0",
            "started_on": "2099-01-01",
            "ends_on": "2098-01-01",
        },
    )
    assert r.status_code == 400
    assert "more than £0" in r.text
    assert "Start date can&#39;t be in the future" in r.text
    assert "End date must be after the start date" in r.text


def test_end_date_counts_as_a_deadline():
    import datetime as dt

    from app.models import Debt
    from app.services.debts import next_deadline

    today = dt.date(2026, 6, 1)
    debt = Debt(ends_on=dt.date(2028, 1, 1))
    assert next_deadline(debt, today) == dt.date(2028, 1, 1)
    assert next_deadline(debt, dt.date(2028, 2, 1)) is None  # passed
    assert next_deadline(Debt(), today) is None


def test_goal_type_is_optional_and_shows_its_icon(client):
    base = {"target": "1000", "start_date": "2026-01-01"}
    r = client.post(
        "/goals/new",
        data={**base, "name": "Rainy day", "kind": "emergency"},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    rainy = _id_from(r, "/goals/")
    assert "/static/logos/goals/emergency.svg" in client.get(f"/goals/{rainy}").text
    assert "/static/logos/goals/emergency.svg" in client.get("/goals").text
    assert client.get("/static/logos/goals/emergency.svg").status_code == 200
    assert client.get("/static/logos/goals/holiday.svg").status_code == 200

    r = client.post("/goals/new", data={**base, "name": "Car"}, follow_redirects=False)
    car = _id_from(r, "/goals/")
    assert "/static/logos/goals/" not in client.get(f"/goals/{car}").text

    # The type can be changed or removed.
    r = client.post(
        f"/goals/{rainy}/edit",
        data={**base, "name": "Rainy day", "kind": "holiday"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "holiday.svg" in client.get(f"/goals/{rainy}").text
    r = client.post(
        f"/goals/{rainy}/edit",
        data={**base, "name": "Rainy day", "kind": ""},
        follow_redirects=False,
    )
    assert "/static/logos/goals/" not in client.get(f"/goals/{rainy}").text

    r = client.post("/goals/new", data={**base, "name": "Bad", "kind": "yacht"})
    assert r.status_code == 400
    assert "Choose a goal type" in r.text


def test_every_listed_provider_has_a_logo():
    from app.providers import PROVIDERS
    from app.web import provider_logo

    assert [p.name for p in PROVIDERS if provider_logo(p.name) is None] == []
    assert provider_logo("Amex") == provider_logo("American Express")


def test_provider_must_come_from_the_list(tmp_path):
    import sqlite3

    app = create_app(f"sqlite:///{tmp_path / 'test.db'}", backup=False)
    with TestClient(app, base_url="http://localhost") as client:
        # Typed loosely, saved as the listed name.
        r = client.post(
            "/pots/new",
            data={"name": "Saver", "kind": "savings", "provider": "nationwide"},
            follow_redirects=False,
        )
        assert r.status_code == 303
        saver = _id_from(r, "/pots/")
        assert "Nationwide" in client.get(f"/pots/{saver}").text
        r = client.post(
            "/debts/new",
            data={"name": "Card", "kind": "credit_card", "lender": "amex"},
            follow_redirects=False,
        )
        assert r.status_code == 303
        assert "American Express" in client.get(r.headers["location"]).text

        r = client.post(
            "/pots/new", data={"name": "Odd", "kind": "savings", "provider": "Bank of Nowhere"}
        )
        assert r.status_code == 400 and "Provider: choose one from the list" in r.text
        r = client.post(
            "/debts/new", data={"name": "Odd", "kind": "loan", "lender": "Bank of Nowhere"}
        )
        assert r.status_code == 400 and "Lender: choose one from the list" in r.text

        # The form offers the list and the picker.
        page = client.get("/pots/new").text
        assert 'id="provider-choices"' in page and "/static/picker.js" in page
        assert client.get("/static/picker.js").status_code == 200

        # A provider saved before the list existed is kept on edit, and shown as text.
        db = sqlite3.connect(tmp_path / "test.db")
        db.execute("UPDATE pots SET provider = 'Bank of Nowhere' WHERE id = ?", (saver,))
        db.commit()
        db.close()
        assert '<span class="pot-provider">Bank of Nowhere</span>' in client.get("/pots").text
        r = client.post(
            f"/pots/{saver}/edit",
            data={"name": "Saver", "kind": "savings", "provider": "Bank of Nowhere"},
            follow_redirects=False,
        )
        assert r.status_code == 303


def test_zero_percent_date_moves_into_the_end_date(tmp_path):
    import sqlite3

    from alembic import command
    from alembic.config import Config

    from app.db import MIGRATIONS_DIR, make_engine, run_migrations

    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0008")
        conn.exec_driver_sql(
            "INSERT INTO debts (name, kind, interest_free_until, ends_on, archived, created_at) "
            "VALUES ('card', 'credit_card', '2027-01-28', NULL, 0, '2026-01-01'),"
            "('loan', 'loan', '2027-01-01', '2029-06-01', 0, '2026-01-01'),"
            "('other', 'other', NULL, NULL, 0, '2026-01-01')"
        )
        # Rows that point at the debts table, which the upgrade rebuilds. They must survive it.
        conn.exec_driver_sql("INSERT INTO people (name, created_at) VALUES ('Me', '2026-01-01')")
        conn.exec_driver_sql(
            "INSERT INTO pots (name, kind, archived, created_at) VALUES "
            "('pot', 'savings', 0, '2026-01-01')"
        )
        conn.exec_driver_sql("INSERT INTO debt_owners VALUES (1, 1), (2, 1)")
        conn.exec_driver_sql("INSERT INTO debt_pots VALUES (1, 1)")
        conn.exec_driver_sql(
            "INSERT INTO debt_updates (debt_id, balance_pence, recorded_at, created_at) VALUES "
            "(1, 50000, '2026-01-01', '2026-01-01'), (2, 900000, '2026-01-01', '2026-01-01')"
        )
    run_migrations(engine)
    con = sqlite3.connect(tmp_path / "old.db")
    ends = dict(con.execute("select name, ends_on from debts"))
    assert ends == {"card": "2027-01-28", "loan": "2029-06-01", "other": None}
    columns = [row[1] for row in con.execute("pragma table_info(debts)")]
    assert "interest_free_until" not in columns
    assert con.execute("select count(*) from debt_updates").fetchone() == (2,)
    assert con.execute("select count(*) from debt_owners").fetchone() == (2,)
    assert con.execute("select count(*) from debt_pots").fetchone() == (1,)
    # Foreign keys are back on for the app afterwards.
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


def test_rates_are_parsed_and_shown():
    from app.money import format_rate, monthly_interest, parse_rate

    assert parse_rate("4.25%") == 425 and parse_rate(" 24.9 ") == 2490 and parse_rate("0") == 0
    for bad in ("abc", "-1", "101", ""):
        with pytest.raises(ValueError):
            parse_rate(bad)
    assert [format_rate(x) for x in (425, 410, 500, 2490, 0)] == [
        "4.25%",
        "4.1%",
        "5%",
        "24.9%",
        "0%",
    ]
    assert monthly_interest(10_000_00, 450) == 3675  # £10,000 at 4.5% AER: about £36.75 a month
    assert monthly_interest(10_000_00, 0) == 0 and monthly_interest(-5, 450) == 0


def test_interest_rates_on_pots_and_debts(client):
    r = client.post(
        "/pots/new",
        data={
            "name": "Saver",
            "kind": "savings",
            "interest": "4.5",
            "opening": "10000",
            "opening_at": "2026-01-01T09:00",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    saver = _id_from(r, "/pots/")
    page = client.get(f"/pots/{saver}").text
    assert "4.5% AER" in page and "£36.75" in page
    assert "4.5% AER" in client.get("/pots").text
    assert 'value="4.5"' in client.get(f"/pots/{saver}/edit").text

    # Only savings accounts and ISAs keep a rate.
    r = client.post(
        "/pots/new",
        data={"name": "Pot", "kind": "monzo_pot", "interest": "3"},
        follow_redirects=False,
    )
    assert "AER" not in client.get(r.headers["location"]).text
    r = client.post("/pots/new", data={"name": "Bad", "kind": "isa", "interest": "lots"})
    assert r.status_code == 400 and "Interest rate:" in r.text

    r = client.post(
        "/debts/new",
        data={
            "name": "Card",
            "kind": "credit_card",
            "interest": "24.9",
            "opening": "2000",
            "opening_at": "2026-01-01T09:00",
        },
        follow_redirects=False,
    )
    card = r.headers["location"]
    page = client.get(card).text
    assert "24.9% APR" in page and "/month" in page
    assert "24.9% APR" in client.get("/debts").text
    r = client.post(
        "/debts/new",
        data={"name": "Mortgage", "kind": "mortgage", "interest": "0"},
        follow_redirects=False,
    )
    page = client.get(r.headers["location"]).text
    assert "Mortgage" in page and "Interest-free" in page


def test_interest_rate_upgrade_keeps_linked_rows(tmp_path):
    import sqlite3

    from alembic import command
    from alembic.config import Config

    from app.db import MIGRATIONS_DIR, make_engine, run_migrations

    engine = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0009")
        conn.exec_driver_sql("INSERT INTO people (name, created_at) VALUES ('Me', '2026-01-01')")
        conn.exec_driver_sql(
            "INSERT INTO pots (name, kind, archived, created_at) VALUES "
            "('pot', 'savings', 0, '2026-01-01')"
        )
        conn.exec_driver_sql(
            "INSERT INTO debts (name, kind, archived, created_at) VALUES "
            "('card', 'credit_card', 0, '2026-01-01')"
        )
        conn.exec_driver_sql("INSERT INTO pot_owners VALUES (1, 1)")
        conn.exec_driver_sql("INSERT INTO debt_owners VALUES (1, 1)")
        conn.exec_driver_sql("INSERT INTO debt_pots VALUES (1, 1)")
        conn.exec_driver_sql(
            "INSERT INTO pot_updates (pot_id, balance_pence, recorded_at, created_at) VALUES "
            "(1, 100, '2026-01-01', '2026-01-01')"
        )
        conn.exec_driver_sql(
            "INSERT INTO debt_updates (debt_id, balance_pence, recorded_at, created_at) VALUES "
            "(1, 100, '2026-01-01', '2026-01-01')"
        )
    run_migrations(engine)
    con = sqlite3.connect(tmp_path / "old.db")
    for table in ("pot_owners", "pot_updates", "debt_owners", "debt_pots", "debt_updates"):
        assert con.execute(f"select count(*) from {table}").fetchone() == (1,), table
    assert "interest_bp" in [r[1] for r in con.execute("pragma table_info(pots)")]
    assert "interest_bp" in [r[1] for r in con.execute("pragma table_info(debts)")]


def test_true_debt_only_shown_with_money_set_aside(client):
    client.post("/debts/new", data={"name": "Loan", "kind": "loan", "opening": "6000"})
    assert "True debt" not in client.get("/debts").text
    page = client.get("/debts/1").text
    assert "£6,000" in page and "True debt" not in page

    client.post("/pots/new", data={"name": "Fund", "kind": "monzo_pot", "opening": "500"})
    r = client.post(
        "/debts/1/edit",
        data={"name": "Loan", "kind": "loan", "pot": "1"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "True debt" in client.get("/debts").text
    assert "After £500 set aside" in client.get("/debts/1").text
