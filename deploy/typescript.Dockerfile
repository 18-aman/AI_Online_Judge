FROM node:22-bookworm-slim
RUN npm install --prefix /opt/ts --no-audit --no-fund --ignore-scripts typescript@5.9.3 @types/node@22.18.0
