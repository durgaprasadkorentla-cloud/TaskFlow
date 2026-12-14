# TaskFlow – Smart Task Management System

TaskFlow is a full-stack task management web application built with Python and Flask. It helps users organize daily activities, manage priorities and deadlines, track progress, and receive reminders.

## Features

- User registration, login and logout
- Secure password hashing
- Password reset through email
- User-specific task management
- Create, edit, complete and delete tasks
- Task priority management (High, Medium, Low)
- Due dates and calendar view
- Search, filter and sort tasks
- Dashboard statistics
- Daily email reminders
- Browser notifications
- REST API for task management
- Automated testing with Pytest

## Technology Stack

| Area | Technologies |
|---|---|
| Backend | Python, Flask |
| Frontend | HTML, CSS, JavaScript |
| Database | SQLite |
| Authentication | Flask sessions, Werkzeug password hashing |
| Email | Gmail SMTP |
| API | REST API, JSON |
| Testing | Pytest |
| Version Control | Git and GitHub |

## Project Structure

```text
TaskFlow/
│
├── app.py
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── .gitignore
├── README.md
│
├── static/
│   ├── css/
│   └── js/
│
├── templates/
│
├── tests/
│   └── test_app.py
│
└── postman/
```

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/durgaprasadkorentla-cloud/TaskFlow.git
cd TaskFlow
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements-dev.txt
```

### 4. Configure environment variables

Create your local `.env` file by copying `.env.example`:

```powershell
Copy-Item .env.example .env
```

Update `.env` with your own values:

- Gmail SMTP username
- Gmail App Password
- A strong, private `SECRET_KEY`
- Application URL
- Cookie security settings

For local development, TaskFlow generates a temporary random secret key if one is not supplied. Set `SECRET_KEY` explicitly for a stable local session configuration. In production, set `APP_ENV=production` and provide `SECRET_KEY`; the application will refuse to start without it.

Never upload your actual `.env` file or commit real credentials.

### 5. Run the application

```bash
python app.py
```

Open:

http://127.0.0.1:5000

## REST API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Application health check |
| GET | `/api/tasks` | Retrieve user tasks |
| POST | `/api/tasks` | Create a task |
| GET | `/api/tasks/<id>` | Retrieve a specific task |
| PUT | `/api/tasks/<id>` | Replace a task |
| PATCH | `/api/tasks/<id>` | Partially update a task |
| DELETE | `/api/tasks/<id>` | Delete a task |
| GET | `/api/reminders/today` | Retrieve today's reminders |

Protected API endpoints require an authenticated session.

## Running Tests

Run the automated test suite:

```bash
python -m pytest -v
```

## Security

- Passwords are stored using secure password hashing.
- Environment variables are used for sensitive configuration.
- User-specific task access is enforced.
- SQL queries use parameterized statements.
- Sensitive configuration and local database files are excluded from Git.

## Future Improvements

- PostgreSQL database integration
- Docker containerization
- Cloud deployment
- Role-based access control
- Enhanced API authentication and documentation

## Application Screenshots

### 1. Login Page
![TaskFlow Login Page](docs/screenshots/login-page.png)

### 2. Dashboard
![TaskFlow Dashboard](docs/screenshots/dashboard.png)

### 3. My Tasks
![TaskFlow My Tasks](docs/screenshots/my-tasks.png)

### 4. Calendar
![TaskFlow Calendar](docs/screenshots/calendar.png)

### 5. Forgot Password
![TaskFlow Forgot Password](docs/screenshots/Forgot%20Password.png)

## Author

**Durga Prasad**

Python Developer | Flask | REST APIs | SQL | Git

---

*TaskFlow is a portfolio project developed to demonstrate Python backend development, database integration, REST API design, authentication, and automated testing.*