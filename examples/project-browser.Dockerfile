FROM node@sha256:8a34c4ab3ea2c5cd194f07e317b2a8f09461d3c8b05c4e34c8ccd56d56024c4d
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers PAARLAUF_BROWSER=firefox
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-pip && \
    /usr/bin/python3 -m pip install --no-cache-dir --no-compile --break-system-packages playwright==1.66.0 && \
    /usr/bin/python3 -I -m playwright install --with-deps firefox && \
    chmod -R a+rX /opt/browsers
