import pytest


class TestAuth:
    async def test_signup_success(self, client):
        resp = await client.post("/client/auth/signup", json={"teamName": "Alpha", "password": "secret"})
        assert resp.status_code == 201

    async def test_signup_duplicate_name_returns_409(self, client):
        await client.post("/client/auth/signup", json={"teamName": "Alpha", "password": "secret"})
        resp = await client.post("/client/auth/signup", json={"teamName": "Alpha", "password": "other"})
        assert resp.status_code == 409

    async def test_signup_missing_name_returns_400(self, client):
        resp = await client.post("/client/auth/signup", json={"teamName": "", "password": "secret"})
        assert resp.status_code == 400

    async def test_login_success(self, client):
        await client.post("/client/auth/signup", json={"teamName": "Beta", "password": "pass"})
        resp = await client.post("/client/auth/login", json={"teamName": "Beta", "password": "pass"})
        assert resp.status_code == 200
        data = resp.json()
        assert "token" in data
        assert data["team"]["name"] == "Beta"

    async def test_login_wrong_password_returns_401(self, client):
        await client.post("/client/auth/signup", json={"teamName": "Gamma", "password": "right"})
        resp = await client.post("/client/auth/login", json={"teamName": "Gamma", "password": "wrong"})
        assert resp.status_code == 401

    async def test_login_unknown_team_returns_401(self, client):
        resp = await client.post("/client/auth/login", json={"teamName": "NoSuchTeam", "password": "x"})
        assert resp.status_code == 401


class TestLeaderboard:
    async def test_leaderboard_returns_list(self, client):
        resp = await client.get("/client/game/leaderboard")
        assert resp.status_code == 200
        assert "entries" in resp.json()

    async def test_masterboard_returns_characters(self, client):
        resp = await client.get("/client/game/master-board")
        assert resp.status_code == 200
        data = resp.json()
        assert "characters" in data
        assert len(data["characters"]) == 64


class TestTeamProgress:
    async def test_progress_requires_auth(self, client):
        resp = await client.get("/client/team/progress")
        assert resp.status_code == 403

    async def test_progress_returns_team_data(self, authed_client):
        client, token, team_id = authed_client
        resp = await client.get("/client/team/progress")
        assert resp.status_code == 200
        data = resp.json()
        assert data["teamName"] == "TestTeam"
        assert data["totalSolves"] == 0


class TestSessionFlow:
    async def test_start_requires_auth(self, client):
        resp = await client.post("/sessions/start", headers={"X-Team-Id": "fake"})
        assert resp.status_code == 403

    async def test_full_session_flow(self, authed_client):
        client, token, team_id = authed_client

        # Start session
        resp = await client.post(
            "/sessions/start",
            headers={"X-Team-Id": team_id},
        )
        assert resp.status_code == 200
        session = resp.json()
        session_id = session["sessionId"]
        assert session["boardSize"] == 64
        assert session["guessLimit"] > 0

        # Get board
        resp = await client.get(f"/sessions/{session_id}/board")
        assert resp.status_code == 200
        board_data = resp.json()
        assert len(board_data["board"]) == 64

        # Get status
        resp = await client.get(f"/sessions/{session_id}/status")
        assert resp.status_code == 200
        status = resp.json()
        assert status["active"] is True
        assert status["questionsAsked"] == 0

        # Ask a question
        resp = await client.get(f"/sessions/{session_id}/questions")
        assert resp.status_code == 200
        questions = resp.json()["questions"]
        assert questions

        first_q = questions[0]
        ask_body = {"questionId": first_q["questionId"]}
        if first_q["type"] == "enum":
            ask_body["value"] = "any"

        resp = await client.post(f"/sessions/{session_id}/ask", json=ask_body)
        # Could be 200 (answer) or various error codes depending on question type
        assert resp.status_code in (200, 400, 422)

        # Reveal
        resp = await client.post(f"/sessions/{session_id}/reveal")
        assert resp.status_code == 200
        reveal_data = resp.json()
        assert "targetCandidate" in reveal_data

    async def test_session_not_found_returns_404(self, authed_client):
        client, _, _ = authed_client
        resp = await client.get("/sessions/no-such-session/board")
        assert resp.status_code == 404


class TestHealth:
    async def test_health_returns_ok(self, client):
        resp = await client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"

    async def test_root_returns_api_info(self, client):
        resp = await client.get("/")
        assert resp.status_code == 200
        data = resp.json()
        assert data["service"] == "Guess Who API"


class TestDebugEndpoints:
    async def test_list_teams_requires_key(self, client):
        resp = await client.get("/debug/teams")
        assert resp.status_code in (401, 503)

    async def test_list_teams_with_valid_key(self, client):
        resp = await client.get("/debug/teams", headers={"X-Debug-Key": "test-debug-key"})
        assert resp.status_code == 200
        assert "teams" in resp.json()

    async def test_flush_requires_key(self, client):
        resp = await client.post("/debug/flush")
        assert resp.status_code in (401, 503)

    async def test_flush_with_valid_key(self, client):
        resp = await client.post("/debug/flush", headers={"X-Debug-Key": "test-debug-key"})
        assert resp.status_code == 200


class TestChaosEndpoints:
    async def test_status_requires_key(self, client):
        resp = await client.get("/chaos/status")
        assert resp.status_code in (401, 503)

    async def test_status_with_valid_key(self, client):
        resp = await client.get("/chaos/status", headers={"X-Key-Id": "test-chaos-key"})
        assert resp.status_code == 200
        data = resp.json()
        assert "chaosEnabled" in data

    async def test_trigger_enable_disable(self, client):
        resp = await client.post(
            "/chaos/trigger",
            json={"enabled": True},
            headers={"X-Key-Id": "test-chaos-key"},
        )
        assert resp.status_code == 200
        assert resp.json()["chaosEnabled"] is True

        resp = await client.post(
            "/chaos/trigger",
            json={"enabled": False},
            headers={"X-Key-Id": "test-chaos-key"},
        )
        assert resp.status_code == 200
        assert resp.json()["chaosEnabled"] is False
