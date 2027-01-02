FROM node:22-alpine AS builder
WORKDIR /app/packages/node
COPY packages/node/package.json packages/node/tsconfig.json ./
COPY packages/node/src ./src
COPY packages/node/playbooks ./playbooks
RUN npm install --no-audit --no-fund && npm run build && npm prune --omit=dev

FROM node:22-alpine
WORKDIR /app/packages/node
COPY --from=builder /app/packages/node/package.json ./
COPY --from=builder /app/packages/node/node_modules ./node_modules
COPY --from=builder /app/packages/node/dist ./dist
COPY --from=builder /app/packages/node/playbooks ./playbooks
USER node
ENTRYPOINT ["node", "/app/packages/node/dist/index.js"]
