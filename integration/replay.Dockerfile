FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends chromium libatomic1 fonts-liberation \
    && python -m pip install --no-cache-dir playwright==1.66.1
WORKDIR /src
COPY effectport/ effectport/
COPY tests/test_replay.py tests/test_record.py tests/test_skills.py tests/toy.py tests/test_audit.py tests/test_skill.py tests/test_perform.py tests/
COPY lab.py integration/isolation.py ./
ENV HOME=/tmp PYTHONDONTWRITEBYTECODE=1 EFFECTPORT_BROWSER=1 PYTHONPATH=/src:/src/tests
USER 10001:10001
CMD ["sh", "-c", "python isolation.py && exec python -m unittest -v test_replay test_skills test_audit test_perform"]
