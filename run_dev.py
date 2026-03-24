#!/usr/bin/env python
"""BioProSense development launcher.

1. Starts Docker infrastructure (Postgres, Redis, Kafka/Zookeeper)
2. Starts MLflow tracking server locally
3. Configures MLflow experiments
4. Runs Alembic migrations
5. Starts FastAPI via uvicorn

Usage:
    uv run python run_dev.py
"""

import atexit
import logging
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("run_dev")

from src.core.config import get_settings

settings = get_settings()

MLFLOW_URI = settings.mlflow_tracking_uri
UVICORN_HOST = "127.0.0.1"
UVICORN_PORT = 8000
DOCKER_COMPOSE_FILE = Path("docker/docker-compose.yml")

_children: list[subprocess.Popen] = []


def _cleanup() -> None:
    for proc in reversed(_children):
        if proc.poll() is None:
            logger.info("Stopping pid %d …", proc.pid)
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


atexit.register(_cleanup)


def _port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _wait_for_port(host: str, port: int, label: str, max_wait: int = 60) -> None:
    logger.info("Waiting for %s on %s:%d …", label, host, port)
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        if _port_open(host, port):
            logger.info("✓ %s is ready", label)
            return
        time.sleep(1)
    logger.error("✗ %s did not become ready within %ds", label, max_wait)
    sys.exit(1)


# Step 1: Docker (Postgres, Redis, Kafka)
def start_docker_services() -> None:
    logger.info("Starting Docker infrastructure …")
    result = subprocess.run(
        ["docker", "compose", "-f", str(DOCKER_COMPOSE_FILE), "up", "-d", "--wait"],
        capture_output=True, text=True, timeout=180,
    )
    if result.returncode != 0:
        logger.error("Docker compose failed:\n%s", result.stderr)
        sys.exit(1)
    logger.info("✓ Docker services started")
    _wait_for_port("127.0.0.1", 5432, "PostgreSQL")
    _wait_for_port("127.0.0.1", 6379, "Redis")


# Step 2: MLflow (local process)
def start_mlflow() -> subprocess.Popen | None:
    parsed = urlparse(MLFLOW_URI)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 5000

    if _port_open(host, port):
        logger.info("MLflow already running on %s:%d", host, port)
        return None

    Path("mlflow-artifacts").mkdir(exist_ok=True)
    cmd = [
        sys.executable, "-m", "mlflow", "server",
        "--host", host, "--port", str(port),
        "--backend-store-uri", f"sqlite:///{Path('mlflow.db').resolve()}",
        "--default-artifact-root", str(Path("mlflow-artifacts").resolve()),
    ]
    logger.info("Starting MLflow tracking server …")
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
    )
    _children.append(proc)
    _wait_for_port(host, port, "MLflow tracking server", max_wait=30)
    return proc


# Step 3: Configure MLflow experiments
def configure_mlflow_experiments() -> None:
    from src.core.mlflow_config import configure_mlflow
    logger.info("Configuring MLflow experiments …")
    try:
        configure_mlflow()
        logger.info("✓ MLflow experiments configured")
    except Exception as exc:
        logger.warning("MLflow experiment setup failed: %s", exc)


# Step 4: Alembic migrations
def run_migrations() -> None:
    logger.info("Running database migrations …")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        capture_output=True, text=True, timeout=30,
    )
    if result.returncode != 0:
        logger.warning("Migrations failed: %s", result.stderr)
    else:
        logger.info("✓ Database migrations applied")


# Step 5: Uvicorn
def start_uvicorn() -> subprocess.Popen:
    cmd = [
        sys.executable, "-m", "uvicorn", "src.main:app",
        "--host", UVICORN_HOST, "--port", str(UVICORN_PORT), "--reload",
    ]
    logger.info("Starting uvicorn …")
    proc = subprocess.Popen(
        cmd,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
    )
    _children.append(proc)
    _wait_for_port(UVICORN_HOST, UVICORN_PORT, "BioProSense API")
    return proc


def main() -> None:
    logger.info("=" * 60)
    logger.info("BioProSense Development Launcher")
    logger.info("=" * 60)

    start_docker_services()
    start_mlflow()
    configure_mlflow_experiments()
    run_migrations()
    uvicorn_proc = start_uvicorn()

    logger.info("=" * 60)
    logger.info("All services running:")
    logger.info("  PostgreSQL:      localhost:5432")
    logger.info("  Redis:           localhost:6379")
    logger.info("  Kafka:           localhost:9092")
    logger.info("  MLflow UI:       http://127.0.0.1:5000")
    logger.info("  BioProSense API: http://127.0.0.1:%d", UVICORN_PORT)
    logger.info("  Swagger docs:    http://127.0.0.1:%d/docs", UVICORN_PORT)
    logger.info("Press Ctrl+C to stop.")
    logger.info("=" * 60)

    try:
        uvicorn_proc.wait()
    except KeyboardInterrupt:
        logger.info("Shutting down …")


if __name__ == "__main__":
    main()
