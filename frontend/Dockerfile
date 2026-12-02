# syntax=docker/dockerfile:1
# Etapa 1: compilar la página con Node (no llega a la imagen final).
FROM node:22-alpine AS build
WORKDIR /src
# Primero solo los manifiestos: si no cambian, `npm ci` sale de la caché.
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# Etapa 2: solo nginx y los archivos estáticos; Node y node_modules se quedan en la etapa 1.
FROM nginx:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=3 CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
