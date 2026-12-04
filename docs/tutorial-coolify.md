# Tutorial: desplegar Fermenta a Coolify

Aquest tutorial desplega la web com una aplicació Git amb el Dockerfile que hi ha a l’arrel del repositori. Coolify construeix i executa el contenidor; no cal crear workflows, pipelines CI/CD, `docker-compose.yml` ni publicar cap imatge en un registry.

## Abans de començar

Cal tenir:

- Un servidor afegit a Coolify, amb Coolify i el seu proxy operatius.
- Accés a GitHub des de Coolify mitjançant una GitHub App, una deploy key o una URL pública.
- Un domini que apunti al servidor si vols obrir la web amb HTTPS.
- (Opcional) Una instància Home Assistant accessible des del servidor Coolify i un token d’accés de llarga durada.

**La web encara no té inici de sessió propi.** Deixa-la només en una xarxa privada/VPN o protegeix l’accés al domini amb una capa d’autenticació, com Cloudflare Access. No la deixis oberta a Internet sense protecció: qualsevol persona que hi pugui entrar podria veure registres i crear-ne de nous.

## 1. Publica la branca perquè Coolify la pugui llegir

Els canvis de la web són a la branca local `update-develop-latest`. No s’han pujat a `origin`; Coolify no pot clonar canvis que només existeixen al teu ordinador.

Des del repositori, publica aquesta branca quan vulguis que Coolify hi tingui accés:

```sh
git push -u origin update-develop-latest
```

Si prefereixes integrar-ho en una altra branca abans, fes-ho localment i publica aquella branca. No seleccionis `main` o `develop` fins que contingui aquests commits. El hook de Git puja automàticament la versió patch de la web en cada commit local.

## 2. Crea l’aplicació a Coolify

1. Obre el **Projecte** i l’**Environment** on vols allotjar Fermenta.
2. Prem **+ New** i selecciona l’origen GitHub (GitHub App/deploy key) o l’opció de repositori públic.
3. Selecciona el repositori `ha-fermentation-timelapse` i la branca que acabes de publicar.
4. Tria el tipus **Dockerfile** com a build pack/build strategy.
5. Configura aquests valors del repositori:

   | Camp | Valor |
   | --- | --- |
   | Base Directory | `/` (arrel del repositori; segons la pantalla pot aparèixer buit) |
   | Dockerfile Location | `Dockerfile` |
   | Build stage | Deixa el valor per defecte/buit |

El Dockerfile de l’arrel compila React i prepara el backend Python. No triïs Static, Nixpacks/Railpack, Docker Compose ni una imatge Docker existent.

## 3. Configura el domini i el port

1. A la configuració **General**, afegeix el domini, per exemple `fermenta.exemple.cat`.
2. A **Ports Exposes**, posa `8000`.
3. Desa els canvis. Coolify encaminara el domini al port intern i gestionarà TLS si el DNS i el proxy estan ben configurats.

El contenidor escolta a `0.0.0.0:8000`; no cal publicar manualment un port de l’amfitrió.

## 4. Munta l’emmagatzematge persistent

1. Obre la pestanya **Persistent Storage** de l’aplicació.
2. Prem **Add** i selecciona **Volume Mount**.
3. Assigna com a **Destination Path** exactament `/data`.
4. Desa i confirma que el volum queda adjunt a l’aplicació.

La base de dades SQLite i les fotos originals/anotades s’escriuen a `/data`. Sense aquest muntatge, les dades es poden perdre en recrear el contenidor. Per a la primera instal·lació, un volum gestionat per Docker és l’opció més simple. Si tries un **Directory Mount**, assegura’t que el directori de l’amfitrió permet escriure a l’usuari del contenidor (UID `10001`). El volum persistent no substitueix una còpia de seguretat: configura i prova també el backup d’aquest volum.

## 5. Afegeix la versió i informació de build

Ves a **Environment Variables** i crea les variables següents amb **Build time** i **Runtime** activats:

| Variable | Exemple | Notes |
| --- | --- | --- |
| `APP_VERSION` | `0.1.4` | Utilitza la versió que mostra `webapp/frontend/package.json` quan facis el deploy. Es mostra a la UI i a `/api/health`. |
| `GIT_COMMIT` | `$SOURCE_COMMIT` | A **Advanced → Build**, activa que `SOURCE_COMMIT` estigui disponible durant el build. Si Coolify no resol el valor automàticament, posa manualment el SHA del commit desplegat. |
| `BUILD_DATE` | `2026-12-04T12:00:00Z` | Escriu la data/hora UTC del build. Coolify no la genera automàticament en aquesta configuració. |

Coolify permet variables d’aplicació com a build args. El Dockerfile declara i consumeix `ARG APP_VERSION`, `ARG GIT_COMMIT` i `ARG BUILD_DATE`. Si la pantalla ofereix **Build arguments: Managed manually in Dockerfile**, tria-la perquè els `ARG` ja estan declarats al Dockerfile; si mantens la injecció automàtica, comprova al log que cada valor arriba al build.

`APP_VERSION` s’ha de donar tant al frontend durant la compilació com al backend en runtime; per això mantén activades les dues disponibilitats. Els valors de Git i build date també s’utilitzen al backend per informar `/api/health`.

## 6. (Opcional) Connecta Home Assistant

Sense aquestes variables, la web continua funcionant amb entrada manual. Per habilitar el botó **Captura HA**:

1. A Home Assistant, crea un token de llarga durada des del perfil de l’usuari.
2. A Coolify, a **Environment Variables**, afegeix les variables següents com a **Runtime only** (no disponibles durant el build):

   | Variable | Exemple | Necessària |
   | --- | --- | --- |
   | `HA_URL` | `http://homeassistant:8123` | Sí |
   | `HA_TOKEN` | token de Home Assistant | Sí; marca’l com a secret/locked a Coolify |
   | `HA_CAMERA_ENTITY` | `camera.fermentador` | Sí |
   | `HA_TEMPERATURE_ENTITY` | `sensor.fermentador_temperature` | Sí |
   | `HA_HUMIDITY_ENTITY` | `sensor.fermentador_humidity` | No |
   | `HA_WIFI_ENTITY` | `sensor.camera_wifi_signal` | No |
   | `HA_BATTERY_ENTITY` | `sensor.camera_battery` | No |
   | `HA_PRESSURE_ENTITY` | `sensor.room_pressure` | No |

3. Assegura’t que el servidor/contenidor de Coolify pot arribar a `HA_URL`. El nom `homeassistant` només funcionarà si aquesta adreça és resoluble des del contenidor; si no, utilitza una adreça IP o hostname accessible. El sensor Wi‑Fi ha de tenir un estat numèric en dBm; si exposa l’SSID com a atribut `ssid` o `network_name`, també es desa.
4. Desa les variables. El token es queda al backend i no s’envia al navegador.

La captura llegeix els estats configurats i la imatge de `camera_proxy` de Home Assistant. La temperatura s’escriu sobre la còpia anotada; l’original, l’EXIF disponible i els atributs dels sensors es guarden juntament amb la mesura.

## 7. Desplega

1. Prem **Deploy**.
2. Obre **Deployment Logs** i espera que acabin les etapes `frontend-build`, `backend-build` i `runtime` sense errors.
3. Si has afegit o canviat `APP_VERSION`, `GIT_COMMIT` o `BUILD_DATE`, fes un nou **Deploy/Redeploy** perquè són valors de build. Si només has canviat variables `HA_*`, reinicia/recrea el contenidor perquè són de runtime.

El primer desplegament crea l’esquema SQLite automàticament durant l’arrencada. No cal executar migracions manualment.

## 8. Comprova que funciona

1. Obre `https://fermenta.exemple.cat/api/health`. La resposta ha d’incloure `"status":"ok"`, la versió, el commit i la data de build.
2. Obre el domini arrel i comprova que al peu de pàgina apareix `WEB v0.1.4` (o la versió del desplegament).
3. Desa una mesura manual amb una fotografia. Comprova que apareix a l’historial, amb temperatura i la foto anotada.
4. Si has configurat Home Assistant, comprova que apareix **Captura HA** i fes una captura de prova.
5. Redeploya una vegada i comprova que els registres i les imatges continuen a l’historial. Això valida que `/data` és persistent.

Si el domini no carrega, revisa que **Ports Exposes** sigui `8000`, que el DNS apunti al servidor i que els logs mostrin Uvicorn escoltant a `0.0.0.0:8000`. Si la salut respon però la UI falla, consulta els logs del contenidor i comprova que l’etapa frontend ha generat els assets. Si HA falla, verifica les entitats, el token i la connectivitat de xarxa des del servidor Coolify.

## Referències oficials de Coolify

- [Dockerfile des d’un repositori Git](https://coolify.io/docs/applications/builds/dockerfile)
- [Variables d’entorn i build arguments](https://coolify.io/docs/applications/configuration/environment-variables)
- [Emmagatzematge persistent](https://coolify.io/docs/applications/configuration/persistent-storage)
- [Configuració general de l’aplicació](https://coolify.io/docs/applications/configuration/general)
