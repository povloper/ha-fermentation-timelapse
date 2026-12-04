# Tutorial: desplegar Fermenta a Coolify

Aquest tutorial desplega la web com una aplicació Git amb el Dockerfile que hi ha a l’arrel del repositori. Coolify construeix i executa el contenidor; no cal crear workflows, pipelines CI/CD, `docker-compose.yml` ni publicar cap imatge en un registry.

## Abans de començar

Cal tenir:

- Un servidor afegit a Coolify, amb Coolify i el seu proxy operatius.
- Accés a GitHub des de Coolify mitjançant una GitHub App, una deploy key o una URL pública.
- Un domini que apunti al servidor si vols obrir la web amb HTTPS.

**La web encara no té inici de sessió propi.** Deixa-la només en una xarxa privada/VPN o protegeix l’accés al domini amb una capa d’autenticació, com Cloudflare Access. No la deixis oberta a Internet sense protecció: qualsevol persona que hi pugui entrar podria veure registres i crear-ne de nous.

## 1. Connecta la branca `main`

Els canvis de la web ja són a `main`. Connecta Coolify a aquesta branca perquè és la branca de producció.

Fes els canvis localment, crea un commit i publica'l a `main`. El hook `.githooks/pre-commit` incrementa automàticament la versió patch de la web i afegeix els manifests al commit. No cal editar cap variable de versió.

## 2. Crea l’aplicació a Coolify

1. Obre el **Projecte** i l’**Environment** on vols allotjar Fermenta.
2. Prem **+ New** i selecciona l’origen GitHub (GitHub App/deploy key) o l’opció de repositori públic.
3. Selecciona el repositori `ha-fermentation-timelapse` i la branca `main`.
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
3. Desa els canvis. Coolify encaminarà el domini al port intern i gestionarà TLS si el DNS i el proxy estan ben configurats.

El contenidor escolta a `0.0.0.0:8000`; no cal publicar manualment un port de l’amfitrió.

## 4. Munta l’emmagatzematge persistent

1. Obre la pestanya **Persistent Storage** de l’aplicació.
2. Prem **Add** i selecciona **Volume Mount**.
3. Assigna com a **Destination Path** exactament `/data`.
4. Desa i confirma que el volum queda adjunt a l’aplicació.

La base de dades SQLite i les fotos originals/anotades s’escriuen a `/data`. Sense aquest muntatge, les dades es poden perdre en recrear el contenidor. Per a la primera instal·lació, un volum gestionat per Docker és l’opció més simple. Si tries un **Directory Mount**, assegura’t que el directori de l’amfitrió permet escriure a l’usuari del contenidor (UID `10001`). El volum persistent no substitueix una còpia de seguretat: configura i prova també el backup d’aquest volum.

## 5. Activa els desplegaments automàtics

1. Obre **Advanced → Deployment**.
2. A **Auto deploy**, selecciona **Deploy on push (webhooks)**. Si has connectat el repositori amb la GitHub App de Coolify, normalment ja queda activat. Amb una URL de repositori públic o una deploy key, configura també el webhook de GitHub que indica Coolify.
3. Comprova que el webhook està subscrit a pushes i que l’aplicació segueix la branca `main`.

A partir d’aquí, cada push a `main` inicia un desplegament i Coolify construeix el Dockerfile del commit més recent. Si entren diversos pushes mentre hi ha desplegaments pendents, Coolify pot cancel·lar els que encara no han començat i desplegar el més nou.

La versió ve de `webapp/frontend/package.json` i es mostra a la UI. El hook local la puja a cada commit. `/api/health` informa també el commit desplegat (variable integrada `SOURCE_COMMIT`) i la data UTC generada pel Dockerfile. No afegeixis variables manuals `APP_VERSION`, `GIT_COMMIT` ni `BUILD_DATE` a Coolify.

## 6. Connecta Blink directament

No cal configurar Home Assistant ni afegir variables d’entorn per a Blink. Després del primer desplegament:

1. Obre el domini de l’aplicació i prem **Connecta Blink** a la barra lateral.
2. Introdueix el correu i la contrasenya del compte Blink.
3. Si Blink envia un codi per correu o SMS, introdueix-lo al pas de verificació.
4. Si tens més d’una càmera, selecciona la que vols fer servir.

La contrasenya només es fa servir durant l’inici de sessió. El token de renovació queda desat a `/data/blink_auth.json`, amb permisos restringits, perquè la connexió sobrevisqui als redeploys. La contrasenya no es desa. Pots desconnectar Blink des del mateix modal; això elimina el token del volum.

La captura directa fa servir blinkpy (la mateixa llibreria que fa servir la integració Blink de Home Assistant). Les sessions automàtiques i **Captura ara** demanen la imatge directament a Blink. L’interval mínim és d’un minut; deixa més temps entre captures quan puguis per reduir les activacions de la càmera i les peticions al servei.

## 7. Desplega

1. Prem **Deploy** per fer el primer desplegament.
2. Obre **Deployment Logs** i espera que acabin les etapes frontend-build, backend-build i runtime sense errors.
3. En endavant, cada push a `main` inicia el desplegament automàtic.

El primer desplegament crea l’esquema SQLite automàticament durant l’arrencada. No cal executar migracions manualment.

## 8. Comprova que funciona

1. Obre `/api/health` al domini. La resposta ha d’incloure `status: ok`, la versió, el commit, la data de build i `blink_connected`.
2. Obre el domini arrel i comprova que al peu de pàgina apareix la versió actual de la web.
3. Connecta Blink des de la sidebar. La connexió ha d’aparèixer activa i la càmera seleccionada.
4. Crea una sessió i comprova que es desa una captura directa de Blink. Revisa la temperatura en °C, el senyal Wi-Fi, la bateria i els altres estats disponibles.
5. Redeploya una vegada i comprova que tant els registres com la connexió Blink es mantenen. Això valida que /data és persistent.

Si el domini no carrega, revisa que **Ports Exposes** sigui 8000, que el DNS apunti al servidor i que els logs mostrin Uvicorn escoltant a `0.0.0.0:8000`. Si Blink demana un codi nou o el token caduca, torna a connectar el compte des del modal Blink.

## Referències oficials de Coolify

- [Dockerfile des d’un repositori Git](https://coolify.io/docs/applications/builds/dockerfile)
- [Variables d’entorn i build arguments](https://coolify.io/docs/applications/configuration/environment-variables)
- [Emmagatzematge persistent](https://coolify.io/docs/applications/configuration/persistent-storage)
- [Configuració general de l’aplicació](https://coolify.io/docs/applications/configuration/general)
