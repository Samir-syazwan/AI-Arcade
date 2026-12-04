"""Gateway -> game services: allow-list, internal headers, errors, results and leaderboards.

The three game services are replaced by an httpx.MockTransport so these tests
need no other process. test_integration.py runs the real services.
"""
from __future__ import annotations

import json

import httpx
import pytest

from gateway import config, db, proxy, results
from gateway.db import Result, User, new_game_id

from gateway.tests.conftest import PASSWORD, register

GID = "a" * 32
OTHER = "b" * 32
SECRET = "test-only-internal-secret-0123456789abcdef"
PORTS = {8301: "mystery", 8302: "kitchen", 8303: "quiz"}


class FakeServices:
    """Answers like the three game services. ``replies[(game, method, path)]`` overrides a reply."""

    def __init__(self):
        self.seen: list[httpx.Request] = []
        self.replies: dict = {}
        self.down: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        game = PORTS[request.url.port]
        if game in self.down:
            raise httpx.ConnectError("refused", request=request)
        if request.headers.get("x-internal-secret") != SECRET:
            return httpx.Response(403, json={"error": {"code": "forbidden", "message": "Calls must come through the gateway."}})
        reply = self.replies.get((game, request.method, request.url.path))
        if callable(reply):
            return reply(request)
        if reply is not None:
            return reply
        return httpx.Response(200, json={"id": GID, "game": game, "status": "playing"})


@pytest.fixture
def services():
    fake = FakeServices()
    proxy.set_transport(httpx.MockTransport(fake))
    results.clear_cache()
    yield fake
    proxy.set_transport(None)
    results.clear_cache()


def finished(game: str, game_id: str = GID, **over) -> dict:
    base = {"mystery": ("won", 1, 4), "kitchen": ("served", 8, 1), "quiz": ("finished", 30, 5)}[game]
    result = {"game_ref": f"{game}:{game_id}", "outcome": base[0], "points": base[1], "effort": base[2], **over}
    return {"id": game_id, "status": "finished", "result": result}


def me(client) -> dict:
    return client.get("/api/me").json()["user"]


def add_player(username: str) -> User:
    with db.SessionLocal() as s:
        user = User(email=f"{username}@example.com", username=username, game_id=new_game_id(),
                    password_hash="x")
        s.add(user)
        s.commit()
        return user


def add_result(user: User, game: str, n: int, outcome: str, points: int, effort: int) -> None:
    with db.SessionLocal() as s:
        s.add(Result(user_id=user.id, game=game, game_ref=f"{game}:{n:032x}", outcome=outcome,
                     points=points, effort=effort))
        s.commit()
    results.clear_cache()


# ---------- the allow-list ----------
def test_must_be_signed_in(client, services):
    assert client.post("/api/games/quiz/games", json={"topic": "Space"}).status_code == 401
    assert client.get("/api/leaderboard/quiz").status_code == 401
    assert services.seen == []


@pytest.mark.parametrize("method,url", [
    ("GET", "/api/games/chess/games"),                       # not a game
    ("GET", "/api/games/quiz/admin"),                        # not on the list
    ("GET", "/api/games/quiz/games"),                        # wrong method
    ("POST", f"/api/games/quiz/games/{GID}/cook"),           # another game's action
    ("GET", f"/api/games/mystery/games/{GID}/../../secret"),
    ("GET", "/api/games/mystery/games/not-a-real-id"),
    ("POST", "/api/games/quiz/results"),
    ("DELETE", f"/api/games/quiz/games/{GID}"),
])
def test_only_listed_paths_are_forwarded(signed_in, services, method, url):
    r = signed_in.request(method, url, json={})
    assert r.status_code in (404, 405)
    assert "error" in r.json()
    assert services.seen == []


def test_every_listed_path_reaches_its_service(signed_in, services):
    calls = [
        ("POST", "mystery", "games"), ("GET", "mystery", f"games/{GID}"),
        *(("POST", "mystery", f"games/{GID}/{a}") for a in ("ask", "search", "files", "accuse", "confirm")),
        ("POST", "kitchen", "games"), ("GET", "kitchen", f"games/{GID}"), ("POST", "kitchen", f"games/{GID}/cook"),
        ("GET", "quiz", "topics"), ("POST", "quiz", "games"), ("GET", "quiz", f"games/{GID}"),
        ("POST", "quiz", f"games/{GID}/next"), ("POST", "quiz", f"games/{GID}/answer"),
        ("GET", "quiz", "health"),
    ]
    for method, game, path in calls:
        r = signed_in.request(method, f"/api/games/{game}/{path}", json={} if method == "POST" else None)
        assert r.status_code == 200, (game, path, r.text)
        assert services.seen[-1].url.path == f"/{path}"
        assert services.seen[-1].url.port == {v: k for k, v in PORTS.items()}[game]


def test_gateway_adds_identity_and_drops_page_headers(signed_in, services):
    player = me(signed_in)
    signed_in.post("/api/games/quiz/games", json={"topic": "Space"},
                   headers={"x-player-id": "AA-HACKER00", "x-internal-secret": "guess", "authorization": "Bearer x",
                            "x-request-id": "req_0123456789abcdef"})
    sent = services.seen[-1]
    assert sent.headers["x-internal-secret"] == SECRET
    assert sent.headers["x-player-id"] == player["game_id"]  # from the token, not the page
    assert sent.headers["x-request-id"] == "req_0123456789abcdef"
    assert "cookie" not in sent.headers and "authorization" not in sent.headers
    assert json.loads(sent.content) == {"topic": "Space"}


def test_body_limits(signed_in, services):
    big = {"question": "x" * (config.MAX_BODY_BYTES + 1)}
    assert signed_in.post(f"/api/games/mystery/games/{GID}/ask", json=big).status_code == 413
    r = signed_in.post(f"/api/games/mystery/games/{GID}/ask", content=b"{not json",
                       headers={"content-type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_json"
    assert services.seen == []


# ---------- errors ----------
def test_service_errors_are_passed_on_cleanly(signed_in, services):
    services.replies[("quiz", "POST", f"/games/{GID}/answer")] = httpx.Response(
        409, json={"error": {"code": "already_answered", "message": "You already answered this round."}})
    r = signed_in.post(f"/api/games/quiz/games/{GID}/answer", json={"choice": 1})
    assert r.status_code == 409
    assert r.json() == {"error": {"code": "already_answered", "message": "You already answered this round."}}


def test_service_crash_details_never_reach_the_page(signed_in, services):
    services.replies[("kitchen", "GET", f"/games/{GID}")] = httpx.Response(
        500, text="Traceback (most recent call last): File /srv/kitchen/secret.py sk-live-123")
    r = signed_in.get(f"/api/games/kitchen/games/{GID}")
    assert r.status_code == 502
    assert "Traceback" not in r.text and "sk-live" not in r.text and "secret.py" not in r.text


def test_weird_error_code_is_replaced(signed_in, services):
    services.replies[("quiz", "GET", f"/games/{GID}")] = httpx.Response(
        404, json={"error": {"code": "<script>", "message": "No such game."}})
    r = signed_in.get(f"/api/games/quiz/games/{GID}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "error"


def test_wrong_secret_is_a_gateway_problem(signed_in, services, monkeypatch):
    monkeypatch.setenv("INTERNAL_SECRET", "a-different-secret-that-is-also-long-enough-0")
    r = signed_in.get("/api/games/quiz/topics")
    assert r.status_code == 502  # not a 403 for the player


def test_one_service_down_leaves_the_others_working(signed_in, services):
    services.down.add("mystery")
    r = signed_in.post("/api/games/mystery/games")
    assert r.status_code == 503 and r.json()["error"]["code"] == "game_unavailable"
    assert signed_in.get("/api/games/quiz/topics").status_code == 200
    assert signed_in.post("/api/games/kitchen/games").status_code == 200


def test_slow_service_times_out(signed_in, services):
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)
    services.replies[("kitchen", "POST", f"/games/{GID}/cook")] = slow
    r = signed_in.post(f"/api/games/kitchen/games/{GID}/cook", json={})
    assert r.status_code == 504 and r.json()["error"]["code"] == "game_timeout"


def test_new_game_rate_limit(signed_in, services):
    limit = config.LIMITS["new_game"][0]
    for _ in range(limit):
        assert signed_in.post("/api/games/kitchen/games").status_code == 200
    r = signed_in.post("/api/games/kitchen/games")
    assert r.status_code == 429 and "retry-after" in r.headers
    assert len(services.seen) == limit


# ---------- results ----------
def test_finished_game_is_recorded_once(signed_in, services):
    services.replies[("quiz", "GET", f"/games/{GID}")] = httpx.Response(200, json=finished("quiz"))
    for _ in range(3):
        assert signed_in.get(f"/api/games/quiz/games/{GID}").status_code == 200
    with db.SessionLocal() as s:
        rows = s.query(Result).all()
    assert len(rows) == 1 and rows[0].game == "quiz" and rows[0].points == 30
    board = signed_in.get("/api/leaderboard/quiz").json()
    assert board["entries"][0]["score"] == 30 and board["entries"][0]["games"] == 1
    assert board["entries"][0]["you"] is True


@pytest.mark.parametrize("game,path,result", [
    ("quiz", f"games/{GID}", {"points": 51}),                     # above the most a quiz can give
    ("quiz", f"games/{GID}", {"points": -1}),
    ("quiz", f"games/{GID}", {"points": True}),
    ("quiz", f"games/{GID}", {"points": "30"}),
    ("quiz", f"games/{GID}", {"outcome": "won"}),                 # not a quiz outcome
    ("quiz", f"games/{GID}", {"game_ref": f"kitchen:{GID}"}),     # another game's result
    ("quiz", f"games/{GID}", {"game_ref": f"quiz:{OTHER}"}),      # not the game in the path
    ("quiz", f"games/{GID}", {"game_ref": "quiz:1 OR 1=1"}),
    ("mystery", f"games/{GID}", {"points": 2}),
    ("kitchen", f"games/{GID}", {"effort": 10_000}),
])
def test_bad_results_are_not_recorded(signed_in, services, game, path, result):
    body = finished(game)
    body["result"].update(result)
    services.replies[(game, "GET", f"/{path}")] = httpx.Response(200, json=body)
    assert signed_in.get(f"/api/games/{game}/{path}").status_code == 200
    with db.SessionLocal() as s:
        assert s.query(Result).count() == 0


def test_page_cannot_post_a_score(signed_in, services):
    score = {"game_ref": f"quiz:{GID}", "outcome": "finished", "points": 50, "effort": 5}
    assert signed_in.post("/api/leaderboard/quiz", json=score).status_code == 405
    assert signed_in.post("/api/results", json=score).status_code in (404, 405)
    # A body sent to a game route is forwarded to the service, never read as a result.
    signed_in.post(f"/api/games/quiz/games/{GID}/answer", json={"choice": 1, "result": score})
    with db.SessionLocal() as s:
        assert s.query(Result).count() == 0


def test_stream_passes_through_and_records_a_finish(signed_in, services):
    lines = [{"type": "token", "text": "I "}, {"type": "token", "text": "confess."},
             {"type": "state", "game": finished("mystery")}]
    body = "".join(json.dumps(x) + "\n" for x in lines).encode()
    services.replies[("mystery", "POST", f"/games/{GID}/ask/stream")] = httpx.Response(
        200, content=body, headers={"content-type": "application/x-ndjson"})
    r = signed_in.post(f"/api/games/mystery/games/{GID}/ask/stream", json={"suspect": "s1", "question": "Why?"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    assert [json.loads(x) for x in r.text.splitlines()] == lines
    assert signed_in.get("/api/leaderboard/mystery").json()["entries"][0]["score"] == 1


def test_stream_error_before_start_uses_error_shape(signed_in, services):
    services.replies[("mystery", "POST", f"/games/{GID}/ask/stream")] = httpx.Response(
        404, json={"error": {"code": "not_found", "message": "No such game."}})
    r = signed_in.post(f"/api/games/mystery/games/{GID}/ask/stream", json={})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


# ---------- leaderboards ----------
def test_unknown_board(signed_in):
    assert signed_in.get("/api/leaderboard/chess").status_code == 404


def test_each_board_shows_only_its_game(signed_in):
    a, b = add_player("alice"), add_player("bob")
    add_result(a, "quiz", 1, "finished", 40, 5)
    add_result(b, "kitchen", 2, "served", 9, 0)
    quiz = signed_in.get("/api/leaderboard/quiz").json()
    kitchen = signed_in.get("/api/leaderboard/kitchen").json()
    mystery = signed_in.get("/api/leaderboard/mystery").json()
    assert [e["username"] for e in quiz["entries"]] == ["alice"]
    assert [e["username"] for e in kitchen["entries"]] == ["bob"]
    assert mystery["entries"] == [] and mystery["you"] is None


def test_board_shows_username_and_game_id_only(signed_in):
    add_result(add_player("alice"), "quiz", 1, "finished", 40, 5)
    entry = signed_in.get("/api/leaderboard/quiz").json()["entries"][0]
    assert set(entry) == {"rank", "username", "game_id", "score", "games", "you"}
    assert entry["game_id"].startswith(config.GAME_ID_PREFIX)


def test_mystery_ranking_and_ties(signed_in):
    a, b, c, d = (add_player(n) for n in ("alice", "bob", "carol", "dave"))
    add_result(a, "mystery", 1, "won", 1, 5)
    add_result(b, "mystery", 2, "won", 1, 3)   # same solves, fewer questions -> ahead of alice
    add_result(c, "mystery", 3, "won", 1, 5)   # exactly tied with alice
    add_result(d, "mystery", 4, "lost", 0, 1)  # played, solved nothing
    add_result(d, "mystery", 5, "won", 1, 9)
    add_result(d, "mystery", 6, "won", 1, 9)   # two solves -> first
    rows = signed_in.get("/api/leaderboard/mystery").json()["entries"]
    assert [(r["username"], r["rank"], r["score"]) for r in rows] == [
        ("dave", 1, 2), ("bob", 2, 1), ("alice", 3, 1), ("carol", 3, 1)]


def test_kitchen_counts_only_served_points_then_fewer_redos(signed_in):
    a, b = add_player("alice"), add_player("bob")
    add_result(a, "kitchen", 1, "served", 8, 2)
    add_result(b, "kitchen", 2, "served", 8, 0)
    add_result(b, "kitchen", 3, "refused", 0, 2)
    rows = signed_in.get("/api/leaderboard/kitchen").json()["entries"]
    assert [(r["username"], r["rank"]) for r in rows] == [("alice", 1), ("bob", 1)]  # 8 pts, 2 redos each
    add_result(a, "kitchen", 4, "served", 1, 0)
    rows = signed_in.get("/api/leaderboard/kitchen").json()["entries"]
    assert [(r["username"], r["score"]) for r in rows] == [("alice", 9), ("bob", 8)]


def test_quiz_ties_go_to_more_games(signed_in):
    a, b = add_player("alice"), add_player("bob")
    add_result(a, "quiz", 1, "finished", 40, 5)
    add_result(b, "quiz", 2, "finished", 20, 5)
    add_result(b, "quiz", 3, "finished", 20, 5)
    rows = signed_in.get("/api/leaderboard/quiz").json()["entries"]
    assert [(r["username"], r["rank"]) for r in rows] == [("bob", 1), ("alice", 2)]


def test_top_ten_plus_your_own_rank(signed_in):
    for i in range(12):
        add_result(add_player(f"player{i:02d}"), "quiz", i + 1, "finished", 50 - i, 5)
    with db.SessionLocal() as s:
        mine = s.query(User).filter_by(username="ada_l").one()
    add_result(mine, "quiz", 99, "finished", 1, 5)
    board = signed_in.get("/api/leaderboard/quiz").json()
    assert len(board["entries"]) == 10 and board["players"] == 13
    assert not any(e["you"] for e in board["entries"])
    assert board["you"]["rank"] == 13 and board["you"]["username"] == "ada_l"


def test_board_is_cached_then_refreshed_by_a_new_result(signed_in, services):
    a = add_player("alice")
    add_result(a, "quiz", 1, "finished", 10, 5)
    assert signed_in.get("/api/leaderboard/quiz").json()["players"] == 1
    with db.SessionLocal() as s:  # written behind the gateway's back: the cache still shows the old board
        s.add(Result(user_id=a.id, game="quiz", game_ref=f"quiz:{2:032x}", outcome="finished", points=10, effort=5))
        s.commit()
    assert signed_in.get("/api/leaderboard/quiz").json()["entries"][0]["score"] == 10
    services.replies[("quiz", "GET", f"/games/{GID}")] = httpx.Response(200, json=finished("quiz"))
    signed_in.get(f"/api/games/quiz/games/{GID}")  # a recorded result clears the cache
    board = signed_in.get("/api/leaderboard/quiz").json()
    assert board["entries"][0]["score"] == 30 and board["players"] == 2


def test_deleted_player_leaves_the_boards(client, services):
    assert register(client).status_code == 201
    services.replies[("quiz", "GET", f"/games/{GID}")] = httpx.Response(200, json=finished("quiz"))
    client.get(f"/api/games/quiz/games/{GID}")
    add_result(add_player("alice"), "quiz", 1, "finished", 10, 5)
    assert client.get("/api/leaderboard/quiz").json()["players"] == 2  # now cached
    assert client.post("/api/me/delete", json={"password": PASSWORD}).status_code == 200
    with db.SessionLocal() as s:
        assert s.query(Result).filter(Result.game_ref == f"quiz:{GID}").count() == 0
    assert register(client, email="eve@example.com", username="eve_x").status_code == 201
    board = client.get("/api/leaderboard/quiz").json()
    assert [e["username"] for e in board["entries"]] == ["alice"]


def test_leaderboard_rate_limit(signed_in):
    for _ in range(config.LIMITS["leaderboard"][0]):
        assert signed_in.get("/api/leaderboard/quiz").status_code == 200
    assert signed_in.get("/api/leaderboard/quiz").status_code == 429


def test_query_strings_are_not_forwarded(signed_in, services):
    assert signed_in.get(f"/api/games/kitchen/games/{GID}?x=1/../..&player=AA-OTHER").status_code == 200
    assert services.seen[-1].url.path == f"/games/{GID}" and services.seen[-1].url.query == b""
