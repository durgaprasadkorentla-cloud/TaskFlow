document.addEventListener("DOMContentLoaded", function () {
    const enableButton = document.getElementById("enableNotifications");
    const statusMessage = document.getElementById("notificationStatus");

    // This script is intended for the dashboard page.
    if (!enableButton || !statusMessage) {
        return;
    }

    if (!("Notification" in window)) {
        statusMessage.textContent =
            "Your browser does not support notifications.";
        enableButton.disabled = true;
        return;
    }

    let checkingReminders = false;

    function getNotificationKey(data) {
        const ids = (data.tasks || [])
            .map(task => String(task.id))
            .sort()
            .join(",");

        return `taskflow-reminders-${data.date}-${ids}`;
    }

    async function checkTaskReminders() {
        if (
            Notification.permission !== "granted" ||
            checkingReminders
        ) {
            return;
        }

        checkingReminders = true;

        try {
            const response = await fetch("/api/reminders/today", {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "Accept": "application/json"
                }
            });

            if (!response.ok) {
                throw new Error("Could not fetch reminders.");
            }

            const data = await response.json();
            const tasks = Array.isArray(data.tasks) ? data.tasks : [];

            if (tasks.length === 0) {
                statusMessage.textContent =
                    "No pending tasks due today. Great work!";
                return;
            }

            const notificationKey = getNotificationKey(data);

            if (localStorage.getItem(notificationKey)) {
                statusMessage.textContent =
                    "Your task reminder has already been shown today.";
                return;
            }

            const notification = new Notification(
                "TaskFlow - Daily Reminder",
                {
                    body: `You have ${tasks.length} pending task(s) due today or overdue.`,
                    tag: "taskflow-daily-reminder"
                }
            );

            notification.onclick = function () {
                window.focus();
                notification.close();
            };

            localStorage.setItem(notificationKey, "shown");

            statusMessage.textContent =
                `Reminder sent for ${tasks.length} pending task(s).`;

        } catch (error) {
            console.error("TaskFlow reminder error:", error);

            statusMessage.textContent =
                "Unable to check reminders right now.";
        } finally {
            checkingReminders = false;
        }
    }

    enableButton.addEventListener("click", async function () {
        try {
            const permission = await Notification.requestPermission();

            if (permission === "granted") {
                enableButton.textContent = "Notifications Enabled";
                statusMessage.textContent = "Browser notifications are enabled.";
                checkTaskReminders();
            } else {
                statusMessage.textContent =
                    "Notification permission was not granted.";
            }
        } catch (error) {
            console.error(error);
            statusMessage.textContent =
                "Unable to enable browser notifications.";
        }
    });

    if (Notification.permission === "granted") {
        enableButton.textContent = "Notifications Enabled";
        statusMessage.textContent = "Notifications are enabled.";
        checkTaskReminders();

        // Check again while the dashboard remains open.
        setInterval(checkTaskReminders, 5 * 60 * 1000);

        document.addEventListener("visibilitychange", function () {
            if (!document.hidden) {
                checkTaskReminders();
            }
        });
    } else if (Notification.permission === "denied") {
        statusMessage.textContent =
            "Notifications are blocked. Change this in your browser settings.";
    }
});