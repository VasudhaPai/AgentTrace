FROM python:3.11.17-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /opt/agent-trace
COPY --chown=65532:65532 agent/run_task.py ./run_task.py
COPY --chown=65532:65532 agent/bypass_probe.py ./bypass_probe.py
COPY --chown=65532:65532 agent/task_wrapper.py ./task_wrapper.py
RUN mkdir -p /opt/agent-trace/evidence-output && chown 65532:65532 /opt/agent-trace/evidence-output
USER 65532:65532

CMD ["python", "/opt/agent-trace/run_task.py", "--scenario", "B1"]
