# Mesura experimental del creixement visible

La pestanya **Fotogrames → Visió artificial** pot estimar l'altura visible de la massa amb tres detectors clàssics de píxels: llindar de brillantor (gris ≥150), vora de brillantor i recompte de píxels clars (gris ≥155 en almenys el 55% de la fila). La vista compara els tres mètodes per defecte; es pot triar un detector o una versió d'anàlisi. El gràfic mostra un factor respecte de la primera detecció fiable (`x1.00`, `x1.72`), no un percentatge ni un volum.

## Activar-ho per sessió

Abans de començar una fermentació, deixa marcat **Mesurar el creixement de la massa en aquesta sessió**. La preferència queda desada a les metadades de la sessió. Si la desmarques, es guarden les fotos i sensors de sempre, però no s'executa l'anàlisi automàtica. Pots activar-la en una sessió activa: l'anàlisi posa a la cua també les fotos que ja existeixen. Quan s'acaba, obre **Fotogrames → Visió artificial** per revisar la corba i les imatges anotades.

Les sessions antigues es poden triar des de l'històric i processar explícitament amb **Processar / reprocessar sessió**. Això només llegeix les fotos ja existents. Una versió nova de l'algoritme desa un conjunt separat i conserva els resultats anteriors. El canvi del nom visible no canvia l'identificador intern ni les rutes.

L'anàlisi s'executa una foto cada vegada en un executor de fons, després de desar-la. Redueix les imatges a 640 píxels, en calcula el SHA-256 en streaming i desa les anotacions i mesures sota `analysis/<session_id>/<analysis_version>/`. Els JPEG originals no es modifiquen. Les fotos idèntiques queden marcades com a duplicades i no compten com a nou creixement; la vista de creixement les omet dels gràfics, recomptes i navegador de fotogrames. El camp de rotació guardat amb la captura s'aplica abans de mesurar-la.

## Instal·lació o actualització amb el ZIP

1. Descarrega `ha-fermentation-timelapse.zip` i puja'l a `/config` amb File Editor o el complement Terminal & SSH.
2. Al Terminal de Home Assistant executa:

   ```sh
   unzip -o /config/ha-fermentation-timelapse.zip 'custom_components/fermentation_timelapse/*' -d /config
   ```

3. Reinicia Home Assistant des de **Configuració → Sistema → Reinicia Home Assistant**.
4. Recarrega el navegador amb `Ctrl+F5` (a mòbil, tanca i torna a obrir l'aplicació).

L'extracció actualitza els fitxers de la integració i no toca les sessions ni les fotos de `/media/fermentation_timelapse`.

## Interpretació i límits

Les línies/corbes només són estimacions de l'altura visible dins de la zona interior detectada automàticament. La primera detecció fiable de cada mètode serveix com a referència pròpia. La geometria del recipient i el fons es detecten amb contrast i vores convencionals; fotogrames amb detecció feble, moviment no verificable, errors o hash repetit queden no fiables i obren un buit a la corba. La superposició verda del detector de píxels clars representa els píxels grisos ≥155 dins la zona comptada; la superfície estimada es dibuixa en vermell.

Aquests detectors s'han validat amb imatges sintètiques i la sessió de referència disponible. Això no demostra que funcionin amb qualsevol pot, il·luminació, càmera o angle. Revisa les anotacions abans d'utilitzar les mesures per prendre decisions. No s'utilitza ML, GPU ni dependències noves de visió per computador.
