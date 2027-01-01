# Midwest HR Job Hunter Android app

This directory is the native Android application, separate from the existing Flask development tool.

## Build

The GitHub Actions workflow installs JDK 17, Gradle 8.9 and the Android SDK, runs JVM unit tests, and assembles `app-debug.apk`. The artifact is uploaded as `midwest-hr-job-hunter-debug-apk`.

## Architecture direction

- Kotlin + Jetpack Compose for the Android UI.
- Room for saved jobs, screening evidence, notes, and application tracking.
- Android WorkManager for user-controlled refresh and notifications.
- Extract and port the existing Python qualification rules into tested, UI-independent domain logic; do not duplicate or weaken screening thresholds.
- Normal Android use must not require Termux, a Flask server, or a remote service.
- Job discovery adapters must use verified public employer/ATS sources; no automatic applications.

## First functional vertical slice

Load/import a job → apply the existing salary, experience, role and location screening rules → show explainable qualification evidence → save it locally → update application status → restart and confirm saved state.
