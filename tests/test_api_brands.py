"""Tests for the /api/brands endpoints."""

from unittest.mock import patch, MagicMock
from pathlib import Path


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

class TestCreateBrand:
    @patch("backend.api.brands.file_manager")
    def test_create_brand_success(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        resp = client.post("/api/brands", json={"name": "Acme", "description": "Test brand"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "Acme"
        assert data["description"] == "Test brand"
        assert "id" in data
        mock_fm.create_brand_folder.assert_called_once_with("Acme")

    @patch("backend.api.brands.file_manager")
    def test_create_brand_no_description(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        resp = client.post("/api/brands", json={"name": "MinimalBrand"})
        assert resp.status_code == 200
        assert resp.json()["description"] is None

    def test_create_brand_missing_name(self, client):
        resp = client.post("/api/brands", json={})
        assert resp.status_code == 422


class TestListBrands:
    def test_list_brands_empty(self, client):
        resp = client.get("/api/brands")
        assert resp.status_code == 200
        assert resp.json() == []

    @patch("backend.api.brands.file_manager")
    def test_list_brands_after_create(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        client.post("/api/brands", json={"name": "B1"})
        client.post("/api/brands", json={"name": "B2"})
        resp = client.get("/api/brands")
        assert resp.status_code == 200
        assert len(resp.json()) == 2


class TestGetBrand:
    @patch("backend.api.brands.file_manager")
    def test_get_brand_success(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        create_resp = client.post("/api/brands", json={"name": "Acme"})
        brand_id = create_resp.json()["id"]
        resp = client.get(f"/api/brands/{brand_id}")
        assert resp.status_code == 200
        assert resp.json()["id"] == brand_id

    def test_get_brand_not_found(self, client):
        resp = client.get("/api/brands/nonexistent-id")
        assert resp.status_code == 404


class TestUpdateBrand:
    @patch("backend.api.brands.file_manager")
    def test_update_brand_name(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        create_resp = client.post("/api/brands", json={"name": "Old"})
        brand_id = create_resp.json()["id"]
        resp = client.put(f"/api/brands/{brand_id}", json={"name": "New"})
        assert resp.status_code == 200
        assert resp.json()["name"] == "New"

    @patch("backend.api.brands.file_manager")
    def test_update_brand_partial(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        create_resp = client.post("/api/brands", json={"name": "A", "description": "keep"})
        brand_id = create_resp.json()["id"]
        resp = client.put(f"/api/brands/{brand_id}", json={"name": "B"})
        assert resp.status_code == 200
        assert resp.json()["name"] == "B"
        assert resp.json()["description"] == "keep"

    def test_update_brand_not_found(self, client):
        resp = client.put("/api/brands/bad-id", json={"name": "X"})
        assert resp.status_code == 404


class TestDeleteBrand:
    @patch("backend.api.brands.file_manager")
    def test_delete_brand_success(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        create_resp = client.post("/api/brands", json={"name": "Doomed"})
        brand_id = create_resp.json()["id"]
        resp = client.delete(f"/api/brands/{brand_id}")
        assert resp.status_code == 200
        assert resp.json()["detail"] == "Brand deleted"
        assert client.get(f"/api/brands/{brand_id}").status_code == 404

    def test_delete_brand_not_found(self, client):
        resp = client.delete("/api/brands/bad-id")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------

class TestBrandPreferences:
    @patch("backend.api.brands.file_manager")
    def test_get_preferences(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        brand = client.post("/api/brands", json={"name": "PrefBrand"}).json()
        resp = client.get(f"/api/brands/{brand['id']}/preferences")
        assert resp.status_code == 200
        prefs = resp.json()
        assert prefs["brand_id"] == brand["id"]
        assert prefs["tone"] == "professional"  # default

    @patch("backend.api.brands.file_manager")
    def test_update_preferences(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        brand = client.post("/api/brands", json={"name": "PrefBrand2"}).json()
        resp = client.put(
            f"/api/brands/{brand['id']}/preferences",
            json={"tone": "casual", "caption_size": 64},
        )
        assert resp.status_code == 200
        assert resp.json()["tone"] == "casual"
        assert resp.json()["caption_size"] == 64

    def test_get_preferences_not_found(self, client):
        resp = client.get("/api/brands/bad-id/preferences")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Presets
# ---------------------------------------------------------------------------

class TestBrandPresets:
    @patch("backend.api.brands.file_manager")
    def test_create_preset(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        brand = client.post("/api/brands", json={"name": "PresetBrand"}).json()
        resp = client.post(
            f"/api/brands/{brand['id']}/presets",
            json={"name": "Default", "settings": '{"foo":"bar"}', "is_default": True},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "Default"
        assert data["brand_id"] == brand["id"]
        assert data["is_default"] is True

    @patch("backend.api.brands.file_manager")
    def test_list_presets(self, mock_fm, client):
        mock_fm.create_brand_folder.return_value = Path("/fake")
        brand = client.post("/api/brands", json={"name": "ListPresets"}).json()
        client.post(
            f"/api/brands/{brand['id']}/presets",
            json={"name": "P1", "settings": "{}"},
        )
        resp = client.get(f"/api/brands/{brand['id']}/presets")
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_create_preset_brand_not_found(self, client):
        resp = client.post(
            "/api/brands/bad-id/presets",
            json={"name": "X", "settings": "{}"},
        )
        assert resp.status_code == 404
