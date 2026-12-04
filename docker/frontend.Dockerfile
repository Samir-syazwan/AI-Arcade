# Nuxt 4: build once, run the self-contained server output with Node.
FROM node:26-slim AS build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npx nuxt prepare && npx nuxt build

FROM node:26-slim
ENV NODE_ENV=production HOST=0.0.0.0 PORT=3100 NITRO_HOST=0.0.0.0 NITRO_PORT=3100
WORKDIR /app
COPY --from=build /src/.output ./.output
USER node
EXPOSE 3100
CMD ["node", ".output/server/index.mjs"]
