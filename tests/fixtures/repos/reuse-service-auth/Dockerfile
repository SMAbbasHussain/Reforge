FROM node:22-alpine
WORKDIR /app
COPY package.json ./
COPY dist ./dist
EXPOSE 8080
CMD ["node", "dist/server.js"]
