# Guia: Blink Outdoor 4 amb Fermentation Timelapse

Aquest tutorial es basa en la càmera **Blink Outdoor 4** que apareix a la captura de la comanda. Fermentation Timelapse desa fotografies noves demanant una captura a Blink; no manté la càmera desperta. L'Outdoor 4 és una càmera de piles que requereix un Sync Module; Blink indica que és compatible amb tots els seus Sync Modules i que dona imatge 1080p. Blink anuncia fins a dos anys de piles amb els paràmetres predeterminats, però l'autonomia real varia amb l'ús: les captures periòdiques addicionals poden reduir-la. La integració oficial de Home Assistant permet demanar fotografies, però **no ofereix vídeo en directe**. [FAQ oficial de l'Outdoor 4](https://support.blinkforhome.com/en_GB/faq-outdoor4/outdoor4-camera-faq) · [Integració Blink de Home Assistant](https://www.home-assistant.io/integrations/blink/).

> La càmera física no s'ha pogut provar amb aquest projecte. La compatibilitat s'ha preparat per al flux que Home Assistant exposa com a entitat `camera.*`; confirma primer que Home Assistant crea aquesta entitat i que l'acció Blink obté una imatge.

## 1. Configura la càmera amb Blink

1. A l'aplicació Blink, posa les piles i configura el Sync Module Core i l'Outdoor 4 seguint l'assistent de Blink.
2. Comprova a l'aplicació Blink que la càmera pot carregar una imatge nova.
3. Mantén la càmera connectada al sistema Blink. Fermentation Timelapse no s'autentica a Blink: fa servir la integració Blink ja configurada a Home Assistant.

## 2. Afegeix Blink a Home Assistant

1. A Home Assistant obre **Configuració → Dispositius i serveis → Afegeix integració**.
2. Cerca **Blink** i inicia sessió amb el correu i la contrasenya del compte Blink.
3. Completa la verificació de dos factors amb el codi rebut per correu o SMS.
4. Espera que Home Assistant acabi de carregar les càmeres. A **Configuració → Dispositius i serveis → Blink → Entitats**, localitza una entitat semblant a `camera.blink_<nom>`.
5. A **Eines per a desenvolupadors → Accions**, executa `blink.trigger_camera` sobre aquesta entitat. Després obre la càmera i comprova que hi ha una imatge. Home Assistant recomana deixar almenys 5 segons entre accions Blink consecutives; la integració del timelapse serialitza les captures Blink i aplica aquest interval mínim també als reintents. [Detalls de l'acció oficial](https://www.home-assistant.io/actions/blink.trigger_camera/).

Si no apareix cap entitat `camera.*`, resol primer l'inici de sessió, el codi 2FA o l'aparellament de la càmera amb el Sync Module a Blink. Fermentation Timelapse només pot seleccionar càmeres que Home Assistant ja exposa.

## 3. Instal·la Fermentation Timelapse

**Amb el ZIP:** descarrega `ha-fermentation-timelapse.zip`, extreu-ne la carpeta `custom_components/fermentation_timelapse` dins de la carpeta de configuració de Home Assistant (`/config/custom_components/fermentation_timelapse`) i reinicia Home Assistant.

**Amb HACS:** a HACS → Integracions → menú ⋮ → Repositoris personalitzats, afegeix el repositori de Fermentation Timelapse com a tipus **Integració**, instal·la'l i reinicia Home Assistant.

Després ves a **Configuració → Dispositius i serveis → Afegeix integració**, cerca **Fermentation Timelapse** i obre l'assistent. No cal editar `configuration.yaml`, crear automatitzacions ni crear helpers.

## 4. Crea la fermentadora

Omple l'assistent així:

| Camp | Valor recomanat |
| --- | --- |
| Nom | `Massa` o el nom del teu recipient |
| Càmera | L'entitat `camera.*` de l'Outdoor 4 |
| Mètode de captura | `Automàtic`; també pots triar `Blink oficial` si aquesta és la integració que has afegit |
| Temperatura / bateria / Wi-Fi | Deixa-ho buit per provar la detecció automàtica. Blink actualitza alguns sensors quan demanes una imatge |
| Humitat | Tria el sensor de la cambra de fermentació, si en tens un |
| Llum | Opcional. Tria un `light.*` o `switch.*` que il·lumini l'escena |
| Espera de llum | 2 segons per començar |
| Interval | 300 segons (5 minuts) per a la primera prova |
| Reintents | 2; espera entre reintents de 10 segons |
| FPS | 10 |
| Emmagatzematge | `/media/fermentation_timelapse` si la ruta `/media` existeix i és accessible |
| Espai mínim lliure | Conserva el valor prudent inicial o ajusta'l a l'espai del teu disc |

Per una càmera alimentada amb piles, comença amb 5 minuts entre captures i mira com es comporta abans de reduir l'interval. Cada fotografia desperta la càmera; no deixis el vídeo en directe obert. Blink avisa que les càmeres de piles i els seus serveis s'han de consultar amb cura. [Documentació Blink](https://www.home-assistant.io/integrations/blink/).

### Captures a les fosques: infraroig, no flaix

L'Outdoor 4 no dispara un flaix blanc amb cada foto. En poca llum utilitza visió nocturna infraroja; la imatge pot sortir en blanc i negre i el LED d'infraroig pot veure's vermell. [Característiques de l'Outdoor 4](https://support.blinkforhome.com/outdoor4-camera-features). Si vols una imatge en color durant la fermentació, selecciona una llum `light.*` o `switch.*` al camp **Llum**. Fermentation Timelapse l'encén abans de demanar la foto, espera els segons configurats i després l'apaga si era apagada abans. Deixa buit el camp si no vols il·luminació addicional.

## 5. Fes una prova curta i crea el timelapse

1. Obre el panell **Fermentació** de la barra lateral.
2. Selecciona la fermentadora i prem **Inicia**. Es crea una sessió i s'intenta una fotografia immediata.
3. Comprova que apareix la fotografia i que el comptador passa a `1`. Espera almenys un interval per comprovar la següent captura.
4. Si la captura falla, obre **Logs i diagnòstic**. La prova **Càmera** comprova l'entitat; **Prova de captura** demana una foto real i indica si s'ha pogut verificar que la imatge és nova. Si l'escena no canvia, la imatge igual es conserva: no es descarta com a error només per ser idèntica.
5. Prem **Finalitza**. Quan hi hagi almenys una fotografia vàlida i FFmpeg tingui l'encoder H.264 `libx264`, es crearà el MP4 en segon pla. Amb zero fotos vàlides no hi ha vídeo; l'error queda registrat. Les fotos originals es conserven.
6. A l'històric pots veure i descarregar el vídeo, regenerar-lo canviant FPS o sobreimpressions, exportar CSV/ZIP i consultar els logs de sessió.

## Què funciona amb cada integració Blink?

- **Blink oficial:** captura sota demanda amb `blink.trigger_camera`; sense vídeo en directe dins de Home Assistant. És l'opció senzilla per començar amb l'Outdoor 4.
- **Blink Plus:** també captura amb `blink_plus.trigger_camera`. Si ja hi ha un vídeo en directe en curs, la integració intenta reutilitzar-ne el fotograma; el panell només mostra el botó de directe si la càmera anuncia que el suporta. [Documentació actual de Blink Plus](https://github.com/akramercury/ha-blink-plus).
- **Automàtic:** detecta la plataforma de l'entitat seleccionada (`blink`, `blink_plus` o una càmera genèrica).

La integració oficial de Blink és basada en el núvol de Blink. No hi ha cap servei de núvol afegit per Fermentation Timelapse, però el compte Blink i la connexió que necessita l'Outdoor 4 continuen sent necessaris.

## Si has volgut dir el Video Doorbell 2K+

La primera captura mostra també un anunci de Video Doorbell 2K+, però la comanda de la segona captura diu **Blink Outdoor 4**. Si al final faràs servir el Doorbell 2K+, prova igualment que Home Assistant el creï com a `camera.*` i adapta el camp de sensor de timbre si vols registrar-lo. No assumeixis que la integració oficial o Blink Plus ja s'han verificat físicament amb aquest model.
