# A fake NAS to sign in with (development and tests only, never deployed): see server.py. The code is
# copied in (rebuild after changing it).
FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /oidc
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt
COPY server.py ./

USER 10001
EXPOSE 9000
CMD ["python", "server.py"]
