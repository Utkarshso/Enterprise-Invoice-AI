FROM node:20-alpine

WORKDIR /app

COPY package*.json ./
RUN npm install

COPY . .

EXPOSE 5173

# Expose Vite on 0.0.0.0 so it maps out of the container
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]