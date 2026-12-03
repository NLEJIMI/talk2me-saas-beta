# TALK2ME V2.9.0 — Live Tools Migration

## Asennus V2.8.1:n päälle
1. Varmuuskopioi SaaS-tietokanta ja GitHubin nykyinen versio. Säilytä myös vanha Mybet-tuotantoversio erillään.
2. Pura ZIP ja kopioi **PAIVITYS/**-kansion sisältö repositoryn juureen, korvaa samannimiset tiedostot. Uudet live_tools.py, live-reveal.* ja giveaway-*.webp ovat pakollisia. Päivitetty Dockerfile kopioi ne konttiin.
3. Commit ja Railway deploy. Tarkista `/health` → `{"ok":true,"build":"2.9.0-live-tools"}`.
4. Avaa Creator Studio → Widgets. Kytkin tallentaa ON/OFF heti; hammasratas avaa yksittäisen widgetin asetukset. Tehtävien sisältöä voi edelleen muokata Manage missions -toiminnon kautta. Kytkimet eivät muuta panoksia, XP-palkintoja tai muita sääntöjä. Pelin kytkeminen pois käytöstä peruuttaa aktiivisen kierroksen ja palauttaa avoimet panokset aiemman pelilogiikan mukaisesti.
5. Avaa Live Tools → valitse Mystery Cases, Lucky Cards tai Slot Machine Draw. Aseta hotkey, animaation kesto ja äänet. Kopioi työkalun oma OBS URL ja lisää OBS Browser Source. Käytä kortissa näkyvää resoluutiota. Läpinäkyvä tausta on oletus. Älä jaa linkkiä. Lähde pysyy samana seuraavissa arvonnoissa.
6. Lisää osallistujia manuaalisesti tai Open chat entries -toiminnolla Kick-chatista. Hotkey voi olla esim. `join` tai `!join`. Kukin työkalu käyttää omaa hotkeyta ja osallistujalistaa. Käyttäjän tunniste estää saman Kick-tilin tuplaliittymisen. Enintään 200 osallistujaa per työkalu. Start Draw sulkee osallistumisen ja valitsee voittajan palvelimella. 30 sekunnin vastausikkuna alkaa arvonnan päätyttyä. Kick-voittajan chat-viesti vahvistaa vastauksen. Manuaalinen osallistuja vahvistetaan Creatorin Confirm response -toiminnolla. Winner did not respond poistaa voittajan listalta ja sulkee arvonnan; Start Draw arpoo uudestaan jäljelle jääneistä. Jos vastausaika päättyy, työkalu piilotetaan automaattisesti ja Creator voi poistaa vastaamattoman voittajan ennen seuraavaa arvontaa. Reset participants tyhjentää listan mutta säilyttää historian. Vain yksi aktiivinen uusi arvonta per yhteisö.
7. Connections → Kick Reconnect. Creatorin OAuth pyytää nyt myös `chat:write`-oikeutta. Varmista Kick Developer Appin Write to Chat feed -oikeus. Memberien OAuth-pyyntöön ei lisätty tätä oikeutta. Uusia Railway-muuttujia ei tarvita. Automaattinen voittajaviestintä edellyttää toimivaa Kick-yhteyttä ja oikeutta. Historian chat-tila näyttää pending/sending/sent/failed/expired/unknown. Epäonnistunut tai epäselvä lähetys ei toistu automaattisesti. Kerro tällöin voittajalle itse chatissa. Twitch/Discord/Telegram chat-osallistumista ei lisätty tässä paketissa.

## Yhteensopivuus
- Lisätään uusia yhteisökohtaisia SQLite-tauluja; ei vanhojen taulujen poistoja tai XP-resettiä.
- V2.8.1:n manuaalinen arvonta ja alkuperäinen OBS-osoite säilyvät Live Toolsin Legacy manual draw -kohdassa. Uudet työkalut käyttävät omia osoitteitaan. Vanhan tuotantoversion osallistujahistorian varsinainen migraatio kuuluu myöhempään Production Migration -pakettiin.
- Käytetään vanhoja 8 Cases / 8 Cards -grafiikoita ja V1.9.1:n yhden nimirullan Slot Machine Draw -animaatiota. Yhteisön logo ja korostusväri näytetään overlayissa, jos logo on asetettu; vanhat siniset/kultaiset laatikko- ja korttigrafiikat pysyvät samoina. Äänet ovat alkuperäisen overlayn Web Audio -äänet. OBS:n äänentoisto ja mahdollinen autoplay-rajoitus pitää testata aidossa lähetyksessä.
- Ei muutoksia kuukausi-XP:n tai Blackjack/Horse Racing -pelien laskentaan.

## Testaus
- 63 Python-palvelintestiä läpäisty kahdessa ajossa (29 + 34); mukana 6 uutta Live Tools -testiä.
- JavaScript-syntaksi tarkistettu Node.js:llä. Paikallinen selain/API-silta testasi työpöydän kytkimet, asetusten avauksen, arvontagallerian, osallistujat, arvonnan, vastausikkunan ja kolme overlaynäkymää sekä mobiilileveyden; 0 JS-poikkeusta. Suora selaimen localhost-navigaatio estyi ympäristön verkkorajoituksessa, joten tuotanto-CSP:n, OBS:n ja Kickin oikean viestilähetyksen hyväksyntätestit ovat edelleen tekemättä.
- V1.9.1:n vanhaa overlayta on mukautettu uuteen API:in, ei testattu kokonaisen oikean lähetyksen läpi.

## Palautus
Jos deploy epäonnistuu, palauta aiempi GitHub-commit. Uudet taulut ovat erillisiä; älä palauta vanhaa DB-varmuuskopiota ilman tarvetta, koska se poistaisi sen jälkeen syntyneet tiedot. Pidä ensin varmuuskopio myös uudesta tietokannasta.
