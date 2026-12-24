FROM node:20-alpine

WORKDIR /app

# Copier les fichiers de configuration npm
COPY package.json package-lock.json ./

# Installer les dépendances
RUN npm install

# Copier le reste du code
COPY . .

EXPOSE 5173

# Mode développement avec hot reload
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
