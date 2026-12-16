# Usar tu ordenador como servidor

El móvil sube el capítulo a tu ordenador, el ordenador hace todo el trabajo (leer los globos, voces, animación,
música) y el móvil reproduce el episodio. Ambos tienen que estar en **la misma wifi**.

## 1. Instalar Docker (una vez)
- **Windows / macOS:** [Docker Desktop](https://www.docker.com/products/docker-desktop/). Ábrelo y espera a que
  indique que el motor está en marcha.
- **Linux:** [Docker Engine](https://docs.docker.com/engine/install/) con el plugin `docker compose`.

## 2. Descargar este repositorio
Botón verde **Code → Download ZIP** en GitHub y descomprímelo (o `git clone`).

## 3. Arrancar el servidor
- **Windows:** doble clic en `iniciar-servidor.bat`. La primera vez, si Windows pregunta, permite el acceso en
  redes privadas. Para que el script abra el puerto del firewall él solo: clic derecho → *Ejecutar como administrador*.
- **macOS / Linux:** `./iniciar-servidor.sh`

La primera vez tarda varios minutos (descarga e instala todo). Al terminar verás algo así:

```
Servidor en marcha.
En la app: Cuenta -> Servidor, escribe esta dirección y pulsa 'Probar y guardar':
    http://192.168.1.50:8000
```

## 4. Conectar la app
Instala la APK (Releases → `apk-latest`), abre la app y ve a **Cuenta (icono arriba a la derecha) → Servidor**.
Escribe la dirección que mostró el script y pulsa **Probar y guardar**.

## Qué hace el servidor en un PC sin tarjeta gráfica
| Parte | Motor | Notas |
|---|---|---|
| Leer los globos | Tesseract | Bien con texto impreso; mejor con escaneos limpios. Elige el idioma del texto al importar. |
| Voces | Piper | Español, inglés, francés, alemán, italiano, portugués y chino. Japonés y coreano usan espeak-ng (suena robótico). Los modelos (~60 MB por voz) se descargan la primera vez que se usan. |
| Traducir entre idiomas | Claude | Opcional: pon `ANTHROPIC_API_KEY=...` en `backend/.env` y reinicia. Sin clave, todos los idiomas leen el texto original. |
| Música | Sintética | Pon tus pistas con licencia en `backend/assets/music/` (`calm*.mp3`, `happy*`, `sad*`, `tense*`). |
| Animación | Zoom y paneo | La opción "Premium (capas 3D)" necesita GPU; sin ella usa la básica. |

Un capítulo de 20 páginas tarda del orden de minutos en un PC normal; las voces son lo más lento.

## Comandos útiles (desde la carpeta `backend`)
- Ver qué está haciendo: `docker compose logs -f worker`
- Parar: `docker compose down`
- Volver a arrancar tras actualizar el código: `docker compose up -d --build`

## Si el móvil no conecta
1. En el navegador del **móvil** abre `http://LA-IP:8000/v1/health`. Debe mostrar `{"ok":true,...}`.
2. Si no carga: el móvil no está en la misma wifi, o el firewall del ordenador bloquea el puerto 8000
   (en Windows, ejecuta `iniciar-servidor.bat` como administrador una vez).
3. Si la IP del ordenador cambia (al reiniciar el router), vuelve a ejecutar el script y actualiza la dirección
   en la app.
