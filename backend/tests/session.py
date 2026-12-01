"""Sign in through the real API in a disposable test schema."""
def sign_in(api):
    body = {"email":"fixture-owner@example.test","password":"fixture-owner-passphrase"}
    response = api.post("/api/auth/register", json=body)
    if response.status_code == 409:
        response = api.post("/api/auth/login", json=body)
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]
