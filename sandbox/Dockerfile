FROM python:3.12-slim
ARG NUMPY_VERSION=2.1.3
ARG PANDAS_VERSION=2.2.3
ARG SCIPY_VERSION=1.14.1
ARG SCIKIT_LEARN_VERSION=1.5.2

# Install the reviewed data tools at image-build time. The runtime sandbox has
# no network, so submissions cannot fetch or replace dependencies.
RUN python -m pip install --no-cache-dir --upgrade "pip>=26.1.2" \
    && python -m pip install --no-cache-dir --disable-pip-version-check \
    --index-url https://pypi.org/simple \
    "numpy==${NUMPY_VERSION}" \
    "pandas==${PANDAS_VERSION}" \
    "scipy==${SCIPY_VERSION}" \
    "scikit-learn==${SCIKIT_LEARN_VERSION}"

RUN useradd --create-home --uid 10001 sandbox
WORKDIR /sandbox
COPY runner.py ./runner.py
USER sandbox
ENTRYPOINT ["python", "-I", "/sandbox/runner.py"]
