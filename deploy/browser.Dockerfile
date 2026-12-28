# The evidence browser: the image a session's browser container is started from, the first time
# that session asks for a picture of a web page it is serving. It holds a browser (Chromium),
# fonts and one small capture script, and nothing else of the factory's: no agent program, no
# `factory` command, no Docker client. It is an image of its own so that the workbench stays
# small, and so that no other image ever has to carry a browser.
# Build from the repository root:  docker build -f deploy/browser.Dockerfile -t foreman-browser:local .
#
# The browser is driven by Playwright, which is in this image only, at one exact version. That
# version decides which Chromium is installed, so the two always fit.
#   /opt/browser/capture.py  the capture script (deploy/browser/capture.py)
#   /opt/browser/chromium    Chromium, as Playwright installs it, with the program that encodes a recording

FROM python:3.12-slim
ARG PLAYWRIGHT_VERSION=1.66.1
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browser/chromium PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# `--with-deps` adds the system libraries Chromium needs and the fonts pages are drawn with.
# `--only-shell` takes the headless build alone: nothing here ever shows a window.
# libatomic1 is for Playwright's own driver, which is a program this base image cannot start without it.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && pip install --no-cache-dir "playwright==${PLAYWRIGHT_VERSION}" \
 && playwright install --with-deps --only-shell chromium \
 && rm -rf /var/lib/apt/lists/* \
 && chmod -R a+rX /opt/browser
COPY deploy/browser/capture.py /opt/browser/capture.py
RUN python -c "import ast, pathlib; ast.parse(pathlib.Path('/opt/browser/capture.py').read_text())"

# Never root. The container runs as the Engine's user id, which is this one in an install. The
# home folder is open to any user id, so that a container started as another one (an Engine run
# from a checkout) still has one; nobody else is ever in the container.
RUN useradd --create-home --uid 1000 browser && chmod 1777 /home/browser
ENV HOME=/home/browser LANG=C.UTF-8
USER browser
WORKDIR /home/browser
CMD ["sleep", "infinity"]
