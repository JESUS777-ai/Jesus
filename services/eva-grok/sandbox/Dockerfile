# Trusted test image: built from the main-branch checkout only.
# Candidate source is never copied into this image or executed during build.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1

COPY services/eva-grok/requirements.txt /tmp/eva-requirements.txt

RUN python -m pip install --no-cache-dir --disable-pip-version-check \
      -r /tmp/eva-requirements.txt \
      "pytest==8.3.5" \
    && rm -f /tmp/eva-requirements.txt

WORKDIR /
