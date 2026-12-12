# Mesura experimental del creixement visible

El creixement es pot analitzar en qualsevol sessió. Els tres detectors clàssics (`brightness_threshold`, `brightness_edge` i `bright_pixels`) comparen l'altura visible de la massa amb la línia inicial que marques. El factor `x1.00` representa el nivell de referència; els valors superiors indiquen una pujada i els inferiors a `x1.00`, una baixada. El detector Llindar de llum conserva transicions sostingudes de contrast més suau que abans descartava per confiança baixa; la seva corba pot continuar on abans quedava interrompuda. El gràfic únic mostra cada detector amb un color propi.

## Configura la primera foto

Quan la sessió tingui una foto, obre **Creixement** o prem **Defineix caixa i línia** a la sessió. Sobre la primera foto, arrossega amb el dit o el ratolí per marcar la zona que conté la massa. Si la caixa queda torta o descentrada, ajusta **Gira la caixa** en passos d’un grau (fins a ±20°) i mou-la amb les fletxes. Després toca o fes clic a la superfície actual per fixar la línia inicial i desa la configuració. Es recalcularan totes les fotos de la sessió.

La caixa i la línia es guarden com a coordenades normalitzades respecte de la foto, no com a píxels. Així es poden aplicar a imatges horitzontals, verticals o amb resolucions diferents. El backend redreça la regió inclinada per mesurar-la i dibuixa la caixa i les línies inclinades sobre cada fotografia. Si canvies l'enquadrament, la càmera o la posició del recipient, torna a dibuixar la caixa i la línia: l'aplicació torna a processar l'històric actiu amb la nova referència. Les fotos noves també s'analitzen amb aquesta configuració.

El navegador de creixement permet passar els fotogrames amb un slider i veure la foto original o una de les tres anotacions Python. Les fotos eliminades no apareixen al gràfic, al navegador ni als recomptes d'aquesta pantalla.

## Funcionament i límits

El backend escala la caixa normalitzada a la mida pròpia de cada foto i busca transicions de brillantor en ambdues direccions, a prop de la superfície fiable anterior. Llindar de llum calcula el nivell de gris de tall a partir del rang tonal de cada foto en lloc d'exigir el nivell fix 150; així continua funcionant quan la massa queda més fosca. Això evita confondre la superfície amb la base del pot o una altra vora de la imatge; si no troba una transició plausible, deixa aquell detector sense dada fiable en lloc de dibuixar un salt fals. Les caigudes visibles també produeixen factors inferiors a `x1.00`. Les fotos duplicades es conserven a la sessió però s'exclouen del creixement per evitar comptar una captura repetida. Les imatges originals no es modifiquen; anotacions i resultats versionats es desen sota `/data/web/analysis/<session-id>/<algorithm-version>/`.

Els detectors només estimen el canvi d'altura dins la zona que marques. Reflexos, ombres, canvis de llum, moviment de càmera o un enquadrament inconsistent poden donar deteccions poc fiables. Revisa les anotacions abans d'utilitzar les mesures. No s'utilitza ML, GPU ni cap servei extern d'algoritmes.

La versió dels algoritmes forma part del codi. En canviar-ne el comportament, actualitza `ANALYSIS_VERSION` a `webapp/backend/growth.py`; els resultats anteriors es conserven en directoris de versió separats.
