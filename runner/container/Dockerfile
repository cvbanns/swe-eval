# Agent container for the evaluation runner.
#
# One Linux confinement that is identical on every host: the runner bind-mounts the
# pinned candidate checkout at /workspace, starts the agent command inside, and
# extracts the patch on the host afterwards. The image carries git, Python and the
# open-source, model-agnostic mini-swe-agent (MIT), which reaches any provider
# through LiteLLM model names such as openai/<model>, anthropic/<model>,
# gemini/<model>, openrouter/<model> or hosted_vllm/<model>. Credentials never
# enter the image; the runner forwards only the variables an adapter spec lists.
#
#   docker build -f runner/container/Dockerfile -t swe-eval-agent:local .
#   python3 runner/run_matrix.py --container-image swe-eval-agent:local ...
#
# Layer a vendor CLI on top with its own Dockerfile (FROM swe-eval-agent:local).
FROM python:3.13.7-slim-bookworm

ARG MINI_SWE_AGENT_VERSION=2.4.6

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory /workspace \
 && useradd --create-home --uid 1000 agent

RUN pip install --no-cache-dir --disable-pip-version-check "mini-swe-agent==${MINI_SWE_AGENT_VERSION}"

# Skip the interactive first-run setup and keep the agent's own config out of $HOME,
# which may not exist when the runner maps the host user into the container.
ENV MSWEA_CONFIGURED=1 \
    MSWEA_GLOBAL_CONFIG_DIR=/tmp/mini-swe-agent \
    PYTHONDONTWRITEBYTECODE=1

USER agent
WORKDIR /workspace
CMD ["mini", "--help"]
