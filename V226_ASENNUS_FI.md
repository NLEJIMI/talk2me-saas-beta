# TALK2ME V2.2.6 – Connections UX & central Telegram bot

Päivitys V2.2.5:n päälle, vain SaaS-beta. Älä asenna vanhaan Mybet-projektiin.

1. Varmuuskopioi SaaS Railway Volume (ja säilytä vanha GitHub-commit).
2. Luo BotFatherissa yksi uusi, koko TALK2ME SaaS -alustalle tarkoitettu botti. Varmista, että botti voi liittyä ryhmiin. Älä käytä Mybetin tuotantobottia tai jo legacy-yhteyteen tallennettua bottia.
3. Lisää SaaS Railway -palveluun yksi uusi ympäristömuuttuja `TELEGRAM_BOT_TOKEN` = uuden keskitetyn botin token. Säilytä kaikki aiemmat muuttujat ja erityisesti STUDIO_ENCRYPTION_KEY muuttumattomana. Muuttujan puuttuminen ei estä palvelimen käynnistymistä; Telegramin uusi Connect on tällöin unavailable.
4. Pura ZIP. Lataa PAIVITYS-kansion tiedostot nykyisen SaaS-repositoryn juureen ja commit. Tarkista /health, build `2.2.6-connections`. Ctrl+F5.
5. Creator Studio > Connections > Telegram > Connect (vanhalle yhteydelle Reconnect). Paina Choose group in Telegram. Valitse haluamasi ryhmä, lisää TALK2ME ylläpitäjäksi ja hyväksy Telegramin ryhmänvalinta. Palaa samaan selaimeen ja paina Finish connection. Ryhmänvalinta vanhenee 10 minuutissa. Jos Telegram ei toimita ryhmän start-parametria, aloita yhteys uudelleen; oikean Telegram-asiakkaan toiminta on vielä varmistettava.
6. Kun ryhmä on vahvistettu, seuranta aktivoidaan automaattisesti. Kerro jäsenille viestien aktiivisuusseurannasta. Member > Earn XP > Telegram > Link account, avaa botti ja paina Start. Lähetä tavallinen teksti ryhmään. Refresh activity / odota automaattista XP-päivitystä.

Yhteinen webhook: PUBLIC_ORIGIN/hooks/telegram/shared. TALK2ME asettaa sen itse. Yhteinen botti voi palvella useita yhteisöjä, mutta sama ryhmä ei voi kuulua kahteen yhteisöön. Aiempiin yhteyksiin ei tehdä muutoksia automaattisesti. Jos botilla on muu webhook tai se on jo linkitetty legacy-bottina, uusi setup hylätään. Creator ei syötä enää tokeneita tai Group ID:tä. Vanhat Telegram-yhteydet säilyvät, ja ne voi vaihtaa Reconnect-toiminnolla. Vanhaa erillistä bottia ei automaattisesti poisteta ryhmästä. Vanhat jäsenlinkitykset ja XP-saldot säilyvät.

Connections: neljä brändilogoilla varustettua korttia, tilat, Connect/Reconnect, tarvittaessa Install bot/Enable tracking. Disconnect ja tekniset tiedot Details-valikossa. Connected kertoo aktivoidusta linkityksestä, ei yksin varmista viestien saapumista. Activity & XP näyttää tapahtumien tilan. Discordin valtuutus, botin REST-tarkistus, XP-seuranta ja käyttöoikeudet säilyvät. Kickin ja Twitchin webhookien ongelmia ei korjata tässä paketissa.

SVG-logot: Simple Icons -projektin brändiglyyfeistä (https://simpleicons.org/). Paikalliset SVG-polut, ei ulkoisia kuvalatauksia. Tavaramerkit kuuluvat omistajilleen.

Testit: `python -m unittest test_foundation test_studio test_activity test_shared_telegram` (25 testiä). `node --check ui.js`. Selain: `python test_connections_ui_optional.py` (Chromium + Playwright, simuloidut API-vastaukset). Vanhojen versioiden erilliset käyttöliittymätestiskriptit eivät enää vastaa V2.2.6:n näkymää. Uusi testi korvaa ne tämän näkymän osalta. Oikeaa Telegramin ryhmänvalintaa, Railwayn Docker-buildia ja live-viestien toimitusta ei ole paikallisesti testattu.
