def register_and_login(
    client,
    name="Test User",
    email="test@example.com",
    password="TestPassword123"
):
    """Register a test account and log into it."""

    register_response = client.post(
        "/register",
        data={
            "name": name,
            "email": email,
            "password": password,
            "confirm_password": password
        },
        follow_redirects=True
    )

    assert register_response.status_code == 200

    login_response = client.post(
        "/login",
        data={
            "email": email,
            "password": password
        },
        follow_redirects=True
    )

    assert login_response.status_code == 200

    return login_response


def test_health_check(client):
    response = client.get("/health")

    assert response.status_code == 200

    data = response.get_json()

    assert data["success"] is True
    assert data["application"] == "TaskFlow"
    assert data["status"] == "running"


def test_dashboard_requires_login(client):
    response = client.get("/")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_user_can_register_and_login(client):
    register_and_login(client)

    with client.session_transaction() as session:
        assert "user_id" in session
        assert session["user_name"] == "Test User"


def test_duplicate_email_registration_is_rejected(client):
    client.post(
        "/register",
        data={
            "name": "First User",
            "email": "duplicate@example.com",
            "password": "TestPassword123",
            "confirm_password": "TestPassword123"
        }
    )

    response = client.post(
        "/register",
        data={
            "name": "Second User",
            "email": "duplicate@example.com",
            "password": "TestPassword123",
            "confirm_password": "TestPassword123"
        }
    )

    assert response.status_code == 200
    assert b"already registered" in response.data


def test_user_can_create_complete_and_delete_task(client):
    register_and_login(client)

    # Create a task.
    response = client.post(
        "/add_task",
        data={
            "title": "Automated Testing Task",
            "description": "Testing TaskFlow with Pytest",
            "priority": "High",
            "due_date": "2030-01-15"
        },
        follow_redirects=True
    )

    assert response.status_code == 200
    assert b"Automated Testing Task" in response.data

    # Retrieve the newly created task.
    tasks_response = client.get("/api/tasks")
    tasks = tasks_response.get_json()["tasks"]

    assert len(tasks) == 1

    task_id = tasks[0]["id"]

    # Complete the task.
    complete_response = client.post(
        f"/complete_task/{task_id}",
        follow_redirects=True
    )

    assert complete_response.status_code == 200

    tasks = client.get("/api/tasks").get_json()["tasks"]

    assert tasks[0]["status"] == "Completed"

    # Delete the task.
    delete_response = client.post(
        f"/delete_task/{task_id}",
        follow_redirects=True
    )

    assert delete_response.status_code == 200

    tasks = client.get("/api/tasks").get_json()["tasks"]

    assert len(tasks) == 0


def test_calendar_requires_login(client):
    response = client.get("/calendar")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_calendar_opens_for_logged_in_user(client):
    register_and_login(client)

    response = client.get("/calendar")

    assert response.status_code == 200
    assert b"Task Calendar" in response.data


def test_api_requires_login(client):
    response = client.get("/api/tasks")

    assert response.status_code == 401

    data = response.get_json()

    assert data["success"] is False


def test_api_rejects_non_object_json_when_creating_task(client):
    register_and_login(client)

    # The create endpoint must accept a JSON object, not arrays or scalars.
    for payload in ([], "not an object", None):
        response = client.post("/api/tasks", json=payload)

        assert response.status_code == 400

        data = response.get_json()

        assert data["success"] is False
        assert data["message"] == "A valid JSON object is required."


def test_api_can_create_and_list_tasks(client):
    register_and_login(client)

    # Create a task using the REST API.
    create_response = client.post(
        "/api/tasks",
        json={
            "title": "API Testing Task",
            "description": "Created through the REST API",
            "priority": "High",
            "due_date": "2030-02-20"
        }
    )

    assert create_response.status_code == 201

    created_data = create_response.get_json()

    assert created_data["success"] is True

    # Retrieve tasks.
    list_response = client.get("/api/tasks")

    assert list_response.status_code == 200

    tasks = list_response.get_json()["tasks"]

    assert len(tasks) == 1
    assert tasks[0]["title"] == "API Testing Task"


def test_users_cannot_access_each_others_tasks(client):
    # First user creates a private task.
    register_and_login(
        client,
        name="User One",
        email="userone@example.com"
    )

    client.post(
        "/add_task",
        data={
            "title": "User One Private Task",
            "description": "This belongs to User One",
            "priority": "High",
            "due_date": ""
        }
    )

    first_user_tasks = client.get("/api/tasks").get_json()["tasks"]

    assert len(first_user_tasks) == 1

    task_id = first_user_tasks[0]["id"]

    # Log out the first user.
    client.post("/logout")

    # Register and log in as a second user.
    register_and_login(
        client,
        name="User Two",
        email="usertwo@example.com"
    )

    # Second user must not see the first user's task.
    dashboard_response = client.get("/")

    assert b"User One Private Task" not in dashboard_response.data

    second_user_tasks = client.get("/api/tasks").get_json()["tasks"]

    assert len(second_user_tasks) == 0

    # Second user must not access the first user's task.
    task_response = client.get(f"/api/tasks/{task_id}")

    assert task_response.status_code == 404

def create_api_task(client):
    """Create a task through the REST API and return its ID."""

    response = client.post(
        "/api/tasks",
        json={
            "title": "TaskFlow API Test",
            "description": "Testing REST API operations",
            "priority": "High",
            "due_date": "2030-05-20"
        }
    )

    assert response.status_code == 201

    return response.get_json()["task_id"]
    

def test_put_replaces_missing_fields_with_defaults(client):
    register_and_login(client)

    task_id = create_api_task(client)

    response = client.put(
        f"/api/tasks/{task_id}",
        json={
            "title": "Completely Replaced Task"
        }
    )

    assert response.status_code == 200

    task = client.get(
        f"/api/tasks/{task_id}"
    ).get_json()["task"]

    assert task["title"] == "Completely Replaced Task"
    assert task["description"] == ""
    assert task["priority"] == "Medium"
    assert task["due_date"] is None
    assert task["status"] == "Pending"


def test_patch_preserves_unspecified_fields(client):
    register_and_login(client)

    task_id = create_api_task(client)

    response = client.patch(
        f"/api/tasks/{task_id}",
        json={
            "priority": "Low"
        }
    )

    assert response.status_code == 200

    task = client.get(
        f"/api/tasks/{task_id}"
    ).get_json()["task"]

    assert task["priority"] == "Low"
    assert task["title"] == "TaskFlow API Test"
    assert task["description"] == "Testing REST API operations"
    assert task["due_date"] == "2030-05-20"
    assert task["status"] == "Pending"


def test_api_rejects_invalid_status(client):
    register_and_login(client)

    task_id = create_api_task(client)

    response = client.patch(
        f"/api/tasks/{task_id}",
        json={
            "status": "In Progress"
        }
    )

    assert response.status_code == 400

    data = response.get_json()

    assert data["success"] is False
    assert data["message"] == "Status must be Pending or Completed."


def test_api_rejects_empty_title_during_patch(client):
    register_and_login(client)

    task_id = create_api_task(client)

    response = client.patch(
        f"/api/tasks/{task_id}",
        json={
            "title": "   "
        }
    )

    assert response.status_code == 400

    data = response.get_json()

    assert data["success"] is False
    assert data["message"] == "Task title cannot be empty."


def test_api_rejects_invalid_json(client):
    register_and_login(client)

    task_id = create_api_task(client)

    response = client.patch(
        f"/api/tasks/{task_id}",
        data="{invalid json",
        content_type="application/json"
    )

    assert response.status_code == 400

    data = response.get_json()

    assert data["success"] is False
    assert data["message"] == "A valid JSON object is required."
