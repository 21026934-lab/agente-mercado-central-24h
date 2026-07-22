# ☁️ Deploy en OCI — Guía paso a paso

Esta guía asume que ya tienes (o vas a tener pronto) una **VM de OCI (Compute Instance)** con
Ubuntu, IP pública asignada, y acceso por SSH con tu llave privada.

## 0. Archivos de esta carpeta

- `app.py` — la aplicación completa (mismo RAG validado en el notebook, servido con Flask).
- `requirements.txt` — dependencias de Python.
- `Dockerfile` — receta para construir la imagen.
- `.dockerignore` — evita meter archivos innecesarios en la imagen.

## 1. Conectarte a la VM por SSH

Desde tu terminal (Mac/Linux) o PowerShell/WSL (Windows), con la llave privada que descargaste
al crear la instancia:

```bash
chmod 400 ruta/a/tu-llave-privada.key
ssh -i ruta/a/tu-llave-privada.key ubuntu@TU_IP_PUBLICA
```

(El usuario por defecto en imágenes Ubuntu de OCI es `ubuntu`).

## 2. Instalar Docker en la VM

Una vez dentro de la VM, por SSH:

```bash
sudo apt-get update
sudo apt-get install -y docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker $USER
```

Cierra la sesión SSH y vuelve a entrar (para que el cambio de grupo tome efecto):

```bash
exit
ssh -i ruta/a/tu-llave-privada.key ubuntu@TU_IP_PUBLICA
```

Verifica que Docker funciona:

```bash
docker --version
```

## 3. Subir el código a la VM

Desde tu computadora (no dentro de la VM), copia la carpeta `deploy_app/` a la VM:

```bash
scp -i ruta/a/tu-llave-privada.key -r deploy_app ubuntu@TU_IP_PUBLICA:~/agente
```

## 4. Configurar el Security List / puerto de red en OCI

Para que el chat sea accesible desde internet, hay que abrir el puerto 8080 en OCI:

1. En la consola de OCI: menú ☰ → **Networking → Virtual Cloud Networks**
2. Entra a la VCN que usa tu instancia → click en la **Subnet** asociada
3. Click en la **Security List** por defecto (o la que uses)
4. **Add Ingress Rules**:
   - Source CIDR: `0.0.0.0/0`
   - IP Protocol: TCP
   - Destination Port Range: `8080`
5. Guarda.

También hay que abrir el puerto en el firewall interno de la propia VM (Ubuntu suele traer
`iptables` gestionado por OCI). Dentro de la VM por SSH:

```bash
sudo iptables -I INPUT -p tcp --dport 8080 -j ACCEPT
sudo netfilter-persistent save
```

(Si el segundo comando no existe, no pasa nada, es solo para que la regla persista tras un
reinicio; si falla, se puede omitir para pruebas).

## 5. Construir y correr el contenedor

Dentro de la VM, por SSH:

```bash
cd ~/agente
docker build -t agente-mercado-central .

docker run -d \
  --name agente \
  -p 8080:8080 \
  -e GEMINI_API_KEY="TU_API_KEY_AQUI" \
  -v ~/agente_data/docs:/app/docs \
  -v ~/agente_data/chroma_db:/app/chroma_db \
  --restart unless-stopped \
  agente-mercado-central
```

Reemplaza `TU_API_KEY_AQUI` con tu API Key real de Gemini.

Los volúmenes (`-v`) hacen que los documentos descargados y la base vectorial persistan en el
disco de la VM, aunque el contenedor se reinicie — así no hay que re-indexar cada vez.

## 6. Verificar que está corriendo

```bash
docker logs -f agente
```

Vas a ver el mismo proceso que en Colab: descarga de documentos, detección de modelos, e
indexación (con las mismas pausas por el límite gratuito de Gemini — la primera vez puede
tardar el mismo tiempo que en Colab, ~20-40 minutos).

Cuando termine, verás `🌐 Servidor escuchando en el puerto 8080`.

Prueba desde tu navegador (en tu computadora, no en la VM):

```
http://TU_IP_PUBLICA:8080
```

También puedes chequear el endpoint de salud:

```
http://TU_IP_PUBLICA:8080/health
```

## 7. Comandos útiles

```bash
# Ver logs en vivo
docker logs -f agente

# Reiniciar el contenedor
docker restart agente

# Detener y eliminar
docker stop agente && docker rm agente

# Reconstruir tras cambios en el código
docker build -t agente-mercado-central .
docker stop agente && docker rm agente
docker run -d --name agente -p 8080:8080 -e GEMINI_API_KEY="..." \
  -v ~/agente_data/docs:/app/docs -v ~/agente_data/chroma_db:/app/chroma_db \
  --restart unless-stopped agente-mercado-central
```

## 8. Evidencia para el challenge

Para el requisito de "Evidencia del Deploy en OCI", captura:
- Una screenshot de `http://TU_IP_PUBLICA:8080` funcionando en el navegador con una pregunta respondida.
- Una screenshot de la consola de OCI mostrando la instancia en estado "Running".
- (Opcional) `docker logs agente` mostrando el arranque exitoso.
