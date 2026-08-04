# 📊 Dashboard de Análisis de Portafolio

Dashboard interactivo en Streamlit que analiza un portafolio de acciones con
datos de Yahoo Finance y emite un veredicto automatizado (**COMPRAR / MANTENER /
VENDER**) por acción usando 4 criterios técnicos: **RSI**, **cruce de medias
SMA 50/200**, **MACD** y **Bandas de Bollinger**.

Incluye **objetivos de precio de compra/venta** por acción y **alertas** cuando
el precio los cruza — dentro de la app y por **email** y/o **Telegram** (incluso
con la app cerrada, gracias a un vigilante en GitHub Actions).

## 📁 Archivos del proyecto

| Archivo | Descripción |
|---|---|
| `app.py` | Dashboard principal de Streamlit. |
| `auth.py` | Pantalla de acceso (login) con usuarios/contraseñas. |
| `analysis.py` | Indicadores, lógica de decisión y evaluación de alertas (reutilizable). |
| `notifications.py` | Envío de alertas por email (SMTP) y Telegram (solo librería estándar). |
| `storage.py` | Guardado permanente de la cartera por usuario en Google Sheets. |
| `alert_checker.py` | Vigilante autónomo de precios (para correr sin la app abierta). |
| `.github/workflows/alertas.yml` | Cron de GitHub Actions que ejecuta el vigilante. |
| `requirements.txt` | Dependencias con versiones fijadas. |
| `portfolio_ejemplo.csv` | Portafolio de muestra con objetivos de precio. |
| `.streamlit/config.toml` | Tema oscuro por defecto. |
| `.streamlit/secrets.toml.example` | Plantilla de credenciales de email. |

---

## 🖥️ 1. Ejecutar localmente

Necesitas Python 3.11 o superior.

```bash
python -m venv venv
source venv/bin/activate        # En Windows: venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Se abre en `http://localhost:8501`. Para probarlo, en la barra lateral sube
`portfolio_ejemplo.csv` o usa el modo manual (viene con `ZM, MSFT, TSLA`).

---

> 🔐 **La app pide login al abrirse.** Los usuarios se definen en la sección
> `[credentials]` de `.streamlit/secrets.toml` (ya incluida en local). Ver
> [sección 4](#-4-acceso-login).

---

## ☁️ 2. Desplegar en Streamlit Community Cloud (compartir por enlace)

1. **Sube el proyecto a GitHub:**

   ```bash
   git init
   git add .
   git commit -m "Dashboard de portafolio con alertas"
   git branch -M main
   git remote add origin https://github.com/TU_USUARIO/TU_REPO.git
   git push -u origin main
   ```

   > `secrets.toml` está en `.gitignore`, así que tus credenciales **no** se suben.

2. Entra en **https://share.streamlit.io** e inicia sesión con GitHub.
3. **New app** → elige el repo, la rama `main` y `app.py` → **Deploy**.
4. En ~1 min tendrás una URL pública (`https://tu-usuario-tu-repo.streamlit.app`)
   para enviar a tu amigo. Cada `git push` actualiza la app automáticamente.

---

## 🔔 3. Alertas de precio de compra / venta

Defines por acción un **objetivo de compra** (avisa si el precio baja hasta ahí)
y/o un **objetivo de venta** (avisa si el precio sube hasta ahí). Hay 3 formas de
recibir el aviso:

### a) Alertas dentro de la app (sin configurar nada)
- Escribe los objetivos en la tabla **🎯 Objetivos de precio** del dashboard, o
  inclúyelos como columnas `Objetivo Compra` / `Objetivo Venta` en tu CSV.
- Al recargar, la app muestra un panel **🔔 Alertas activas** y una notificación
  emergente por cada objetivo cumplido. Los objetivos también aparecen como
  líneas punteadas en el gráfico.

### b) Alertas por email y/o Telegram desde la app
1. Copia `.streamlit/secrets.toml.example` a `.streamlit/secrets.toml` y rellena
   tus datos (en Streamlit Cloud: **App → Settings → Secrets**). Puedes configurar
   **email**, **Telegram** o **ambos**.
2. Marca la casilla **🔔 Enviarme las alertas por …** (aparece con los canales que
   tengas configurados).

> ⚠️ Una app de Streamlit Cloud **se duerme cuando nadie la tiene abierta**, así
> que estas notificaciones solo se envían mientras alguien usa la app. Para
> vigilancia real en segundo plano, usa la opción (c).

### c) Alertas automáticas aunque la app esté cerrada (GitHub Actions) ⭐
El script `alert_checker.py` revisa los precios y envía email por su cuenta.
`.github/workflows/alertas.yml` lo ejecuta con un **cron** (por defecto cada hora
en horario de mercado, L-V).

Configúralo en tu repo de GitHub:
1. **Settings → Secrets and variables → Actions → New repository secret** y añade
   los del canal que quieras usar (uno, otro o ambos):
   - Email: `EMAIL_SMTP_HOST`, `EMAIL_SMTP_PORT`, `EMAIL_USER`, `EMAIL_PASSWORD`, `EMAIL_TO`.
   - Telegram: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
2. Listo: el workflow correrá según el cron. Puedes lanzarlo a mano desde la
   pestaña **Actions → Alertas de precio → Run workflow**.

Los objetivos que vigila salen de `portfolio_ejemplo.csv` (columnas
`Objetivo Compra` / `Objetivo Venta`). Cámbialo por tu propio CSV: desde el
dashboard puedes **descargar tu portafolio con objetivos** y subir ese archivo al
repo con el nombre que use el workflow.

### 📧 Credenciales de email (Gmail)
Usa una **Contraseña de aplicación**, no tu contraseña normal:
1. Activa la verificación en 2 pasos en tu cuenta de Google.
2. Genera una contraseña de aplicación (16 caracteres) y úsala como `EMAIL_PASSWORD`.

### ✈️ Credenciales de Telegram (recomendado: es instantáneo)
1. En Telegram, habla con **@BotFather**, envía `/newbot` y sigue los pasos.
   Copia el **token** que te da → es `TELEGRAM_BOT_TOKEN`.
2. Envíale cualquier mensaje a tu nuevo bot (para que pueda escribirte).
3. Obtén tu **chat_id**: escribe a **@userinfobot**, que te lo devuelve →
   es `TELEGRAM_CHAT_ID`.

Probar el vigilante en local (con el canal que prefieras):
```bash
# Email
export EMAIL_SMTP_HOST=smtp.gmail.com EMAIL_SMTP_PORT=587
export EMAIL_USER=tucorreo@gmail.com EMAIL_PASSWORD="xxxx xxxx xxxx xxxx"
export EMAIL_TO=destino@gmail.com
# Telegram
export TELEGRAM_BOT_TOKEN="123456789:ABCdef..." TELEGRAM_CHAT_ID="123456789"

python alert_checker.py portfolio_ejemplo.csv
```

---

## 🔐 4. Acceso (login)

Al abrir la app aparece una **pantalla de acceso**. Los usuarios y contraseñas se
definen en la sección `[credentials]` de `.streamlit/secrets.toml`:

```toml
[credentials]
"Benjamin Chacon" = "tu-contraseña"
"Matias Mujica" = "otra-contraseña"
```

- **En local** ya está creado con los dos usuarios; solo ejecuta y entra.
- **En Streamlit Cloud**, pega esa misma sección en **App → Settings → Secrets**.
- Las credenciales **no están en el código ni se suben a GitHub** (`secrets.toml`
  está en `.gitignore`), así que no quedan expuestas públicamente.

> 💡 **Recomendación de seguridad:** cambia las contraseñas por unas nuevas (las
> compartidas en el chat conviene rotarlas) y evita reutilizar contraseñas
> personales. Este login protege el acceso a la vista, pero no cifra los datos.

---

## ☁️ 5. Guardado permanente en Google Sheets (opcional)

Sin esto, la cartera solo vive durante la sesión (se pierde al refrescar o cerrar).
Con esto, cada usuario guarda su cartera y su lista de seguimiento en una hoja de
Google, y persisten entre sesiones y dispositivos. Es una configuración de una vez.

### a) Crear la cuenta de servicio de Google
1. Entra en **https://console.cloud.google.com** y crea un proyecto (arriba, "New Project").
2. Ve a **APIs & Services → Library**, busca **Google Sheets API** y pulsa **Enable**.
3. Ve a **APIs & Services → Credentials → Create credentials → Service account**.
   Ponle un nombre y crea. No hace falta asignar roles.
4. Abre la cuenta de servicio creada → pestaña **Keys → Add key → Create new key →
   JSON**. Se descarga un archivo `.json`: guárdalo.

### b) Crear y compartir la hoja de cálculo
5. Crea una hoja nueva en **https://sheets.google.com**.
6. Copia su **ID**: en la URL `https://docs.google.com/spreadsheets/d/`**`ESTO`**`/edit`.
7. Pulsa **Compartir** y comparte la hoja (como *Editor*) con el email de la cuenta
   de servicio (el campo `client_email` del JSON, termina en `iam.gserviceaccount.com`).

### c) Poner las credenciales en los *secrets*
8. En `.streamlit/secrets.toml` (local) o en **Streamlit Cloud → Settings → Secrets**,
   añade el ID de la hoja y el contenido del JSON (ver `.streamlit/secrets.toml.example`):

   ```toml
   GSHEET_ID = "el-id-de-tu-hoja"

   [gcp_service_account]
   type = "service_account"
   project_id = "..."
   private_key = "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n"
   client_email = "...@....iam.gserviceaccount.com"
   # ...resto de campos del JSON...
   ```

Al reiniciar, en "Mi cartera" aparecen los botones **💾 Guardar** y **🔄 Recargar**.
La app crea sola dos pestañas en tu hoja: `cartera` y `seguimiento`.

---

## 🧠 Lógica de recomendación

Cada criterio aporta **+1** (alcista), **−1** (bajista) o **0** (neutral).

| Criterio | +1 (alcista) | −1 (bajista) |
|---|---|---|
| **RSI (14)** | < 30 (sobreventa) | > 70 (sobrecompra) |
| **SMA 50/200** | Golden Cross | Death Cross |
| **MACD** | MACD > señal | MACD < señal |
| **Bollinger** | precio ≤ banda inferior | precio ≥ banda superior |

**Veredicto:** puntuación **≥ +2 → COMPRAR** · **≤ −2 → VENDER** · resto **→ MANTENER**.

> ℹ️ El **veredicto técnico** (arriba) y las **alertas de precio** (objetivos que
> tú fijas) son independientes: el primero analiza indicadores; las segundas,
> umbrales manuales.

---

⚠️ **Aviso:** Herramienta educativa de análisis técnico. **No** es asesoramiento
financiero. Haz tu propia investigación antes de operar.
