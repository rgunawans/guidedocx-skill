# Deployment notes

Set `MONITOR_DEMO_PASSWORD` in the environment before the start. The application stops when it is missing.

    docker build -t infrastructure-monitor .
    docker run -p 8080:8080 -e MONITOR_DEMO_PASSWORD infrastructure-monitor

Check the instance at `/health`. It answers `Healthy`.
