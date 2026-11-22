FROM node:22-alpine AS build

WORKDIR /app

COPY dwv-develop/package.json /dwv-develop/package.json
COPY frontend/package.json .
# The image builds the app; lint tooling remains available in local development.
RUN --mount=type=cache,target=/root/.npm npm pkg delete devDependencies.eslint devDependencies.typescript-eslint devDependencies.@eslint/js devDependencies.eslint-plugin-react-hooks devDependencies.eslint-plugin-react-refresh devDependencies.globals \
    && npm install --prefer-offline --no-audit --no-fund --fetch-timeout=30000 --fetch-retries=1

COPY dwv-develop/src /dwv-develop/src
COPY frontend .
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY dwv-develop/license.txt /usr/share/nginx/html/licenses/DWV-GPL-3.0.txt
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
