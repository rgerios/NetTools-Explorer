FROM node:20-alpine AS build

WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install
COPY . .
# Shown in the sidebar, to tell which version the browser is running.
ARG APP_VERSION=
ENV VITE_APP_VERSION=$APP_VERSION
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
# HTTPS_PORT is filled in when the container starts.
ENV HTTPS_PORT=443 NGINX_ENVSUBST_FILTER=^HTTPS_PORT$
COPY nginx.conf /etc/nginx/templates/default.conf.template
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
