"""Tests for the /api/brands/{brand_id}/projects and /api/projects endpoints."""

from unittest.mock import patch
from pathlib import Path


def _create_brand(client):
    """Helper: create a brand and return its JSON."""
    with patch("backend.api.brands.file_manager") as mock_fm:
        mock_fm.create_brand_folder.return_value = Path("/fake")
        return client.post("/api/brands", json={"name": "TestBrand"}).json()


class TestCreateProject:
    @patch("backend.api.projects.file_manager")
    def test_create_project_success(self, mock_fm, client):
        mock_fm.create_project_folder.return_value = Path("/fake")
        brand = _create_brand(client)
        resp = client.post(
            f"/api/brands/{brand['id']}/projects",
            json={"name": "My Project", "description": "desc"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "My Project"
        assert data["brand_id"] == brand["id"]
        assert data["status"] == "active"

    @patch("backend.api.projects.file_manager")
    def test_create_project_no_description(self, mock_fm, client):
        mock_fm.create_project_folder.return_value = Path("/fake")
        brand = _create_brand(client)
        resp = client.post(
            f"/api/brands/{brand['id']}/projects",
            json={"name": "Minimal"},
        )
        assert resp.status_code == 200
        assert resp.json()["description"] is None

    def test_create_project_brand_not_found(self, client):
        with patch("backend.api.projects.file_manager"):
            resp = client.post(
                "/api/brands/bad-id/projects",
                json={"name": "X"},
            )
            assert resp.status_code == 404


class TestListProjects:
    @patch("backend.api.projects.file_manager")
    def test_list_empty(self, mock_fm, client):
        brand = _create_brand(client)
        resp = client.get(f"/api/brands/{brand['id']}/projects")
        assert resp.status_code == 200
        assert resp.json() == []

    @patch("backend.api.projects.file_manager")
    def test_list_after_create(self, mock_fm, client):
        mock_fm.create_project_folder.return_value = Path("/fake")
        brand = _create_brand(client)
        client.post(f"/api/brands/{brand['id']}/projects", json={"name": "P1"})
        client.post(f"/api/brands/{brand['id']}/projects", json={"name": "P2"})
        resp = client.get(f"/api/brands/{brand['id']}/projects")
        assert resp.status_code == 200
        assert len(resp.json()) == 2


class TestGetProject:
    @patch("backend.api.projects.file_manager")
    def test_get_project_success(self, mock_fm, client):
        mock_fm.create_project_folder.return_value = Path("/fake")
        brand = _create_brand(client)
        project = client.post(
            f"/api/brands/{brand['id']}/projects", json={"name": "Proj"}
        ).json()
        resp = client.get(f"/api/projects/{project['id']}")
        assert resp.status_code == 200
        assert resp.json()["id"] == project["id"]

    def test_get_project_not_found(self, client):
        resp = client.get("/api/projects/bad-id")
        assert resp.status_code == 404


class TestUpdateProject:
    @patch("backend.api.projects.file_manager")
    def test_update_project_name(self, mock_fm, client):
        mock_fm.create_project_folder.return_value = Path("/fake")
        brand = _create_brand(client)
        project = client.post(
            f"/api/brands/{brand['id']}/projects", json={"name": "Old"}
        ).json()
        resp = client.put(
            f"/api/projects/{project['id']}", json={"name": "New"}
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "New"

    @patch("backend.api.projects.file_manager")
    def test_update_project_status(self, mock_fm, client):
        mock_fm.create_project_folder.return_value = Path("/fake")
        brand = _create_brand(client)
        project = client.post(
            f"/api/brands/{brand['id']}/projects", json={"name": "Proj"}
        ).json()
        resp = client.put(
            f"/api/projects/{project['id']}", json={"status": "archived"}
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "archived"

    def test_update_project_not_found(self, client):
        resp = client.put("/api/projects/bad-id", json={"name": "X"})
        assert resp.status_code == 404


class TestDeleteProject:
    @patch("backend.api.projects.file_manager")
    def test_delete_project_success(self, mock_fm, client):
        mock_fm.create_project_folder.return_value = Path("/fake")
        brand = _create_brand(client)
        project = client.post(
            f"/api/brands/{brand['id']}/projects", json={"name": "Doomed"}
        ).json()
        resp = client.delete(f"/api/projects/{project['id']}")
        assert resp.status_code == 200
        assert resp.json()["detail"] == "Project deleted"
        assert client.get(f"/api/projects/{project['id']}").status_code == 404

    def test_delete_project_not_found(self, client):
        resp = client.delete("/api/projects/bad-id")
        assert resp.status_code == 404
