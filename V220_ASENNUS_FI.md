# TALK2ME 2.2.0 Activity & XP – asennus

Tämä on V2.1.2:n päivitys, ei uuden projektin asennus. Tietokannan uudet xp_* taulut luodaan automaattisesti. Vanhaa SQLite-tietokantaa ei korvata. Älä asenna Mybet V1.9.8:n päälle.

1. Varmuuskopioi nykyisen **SaaS**-palvelun /beta-data Volume Railwayn Backups-toiminnolla. Varmista myös nykyinen GitHub-commit. Älä poista Volumea.
2. Pura ZIP. Lataa PAIVITYS-kansion kaikki tiedostot suoraan NLEJIMI/talk2me-saas-beta-repon juureen ja korvaa samannimiset. Älä siirrä PAIVITYS-kansiota kokonaisuutena juureen. Pidä alkuperäiset platform_db.py, overlay.html, overlay.js, overlay.css, railway.json, .gitignore ja test_foundation.py paikallaan.
3. Commit: `TALK2ME V2.2.0 Activity and XP`. Railway rakentaa Docker-imagen uudelleen (discord.py on uusi riippuvuus).
4. Pidä nykyiset PORT=8000, PUBLIC_ORIGIN=https://talk2me-saas-beta-production.up.railway.app, BETA_SIGNUP_CODE, STUDIO_ENCRYPTION_KEY sekä kaikkien alustojen Client ID/Secret -muuttujat ennallaan. Älä vaihda salausavainta. Älä kopioi vanhan Mybet-palvelun bot-tunnuksia tai webhookeja.
5. Tarkista /health, joka palauttaa `{"ok":true,"build":"2.2.0-activity"}`. Kirjaudu ja avaa Floto → Activity & XP. Päivitä Ctrl+F5.
6. Seuranta on aluksi pois päältä kaikilla alustoilla, riippumatta Connections-näkymän Linked-tilasta.

## Ensimmäinen live-testi: Telegram (ei uusia Railway Variables -muuttujia)

- Käytä nykyiseen testiyhteisöön liitettyä dedikoitua Telegram-bottia ja testiryhmää. Ei Mybetin tuotantobottia.
- Creator Studio → Activity & XP → Telegram → Enable tracking. Sovellus kutsuu getWebhookInfo ja kieltäytyy muuttamasta toiseen URL:iin osoittavaa webhookia. Uuden botin webhook asetetaan automaattisesti tähän SaaS-palveluun. Jos botilla on muu aktiivinen poller, käytä eri bottia; API ei voi tunnistaa pollerin käyttöä luotettavasti.
- Member: kirjaudu selaimen incognito-ikkunassa, avaa Floto → Earn XP → Telegram → Link account → Open Telegram and press Start. Paina botin yksityisessä chatissa Start. Linkki on kertakäyttöinen, 5 minuuttia. Palaa sovellukseen ja paina Refresh activity. Botin pitäisi lähettää yksityinen kuittaus (best effort).
- Lähetä omalla Telegram-tilillä tavallinen tekstiviesti testiryhmään. Älä lähetä /komentoa. Tarkista Creatorin Activity & XP → Refresh sekä Memberin Today's XP ja Leaderboard. Oletusarvo 1 XP. Lähetä toinen viesti aikaisintaan 5 sekunnin päästä. Ensimmäisen viestin pitäisi näkyä 1 XP:nä, kahden 2 XP:nä.
- Jos Creatorin omalla tilillä testaat, linkitä henkilökohtainen Telegram-tilisi Activity & XP:n My platform accounts -osiossa erikseen. Creatorin kanavalinkitys ei ole Member-identiteetti.

## Kick

Vain dedikoitu SaaS Developer App. Jos käytät samaa Developer Appia Mybetin kanssa, ÄLÄ vaihda sen webhookia. Luo ensin erillinen sovellus SaaS:lle tai toteuta reititys erikseen. V2.2 ei muuta Kickin Developer Appin webhook-asetusta automaattisesti.

- Kick Developer → Enable Webhooks → Webhook URL: https://talk2me-saas-beta-production.up.railway.app/hooks/kick
- OAuth Redirect URL on edelleen https://talk2me-saas-beta-production.up.railway.app/oauth/kick/callback
- Lisää Railwayhin `KICK_ACTIVITY_ENABLED=1` vasta kun dedikoidun SaaS-appin webhook on oikein. Tarvittaessa käytä juuri sen appin Client ID:tä ja Secretiä ja yhdistä kanava uudelleen. Älä muuta vanhaa Mybet appia.
- Activity & XP → Kick → Enable tracking. Sovellus käyttää App Access Tokenia ja chat.message.sent -tilausta, tarkistaa Kickin RSA-allekirjoituksen ja tilauksen/kanavan tunnisteen. Ei chat:write-oikeutta.
- Member linkittää oman Kick-tilinsä OAuthilla. Lähetä tavallinen viesti oikeaan kanavaan. Tarkista Receiving events + XP. Kickin API:ssa voi esiintyä tilauksen tai toimituksen palvelukohtaisia virheitä, jolloin oikeat API-vastaukset on testattava.

## Discord

- Käytä dedikoitua TALK2ME Discord Applicationia, jossa on bot-käyttäjä. Bot-välilehti → Token. Älä resetoi nykyisen Mybet-botin tokenia.
- Lisää Railwayhin `DISCORD_BOT_TOKEN` dedikoidun botin tokenilla. Redeploy.
- Creator Studio → Connections → Discord → Install bot. Valitse oikea serveri. Botille tarvitaan oikeus nähdä seurattavat tekstikanavat. Tarkista View Channel serverin ja kanavien oikeuksista.
- Gateway käyttää guilds + guild_messages -intentejä. Message Content Intentia ei tarvita tässä versiossa, sillä lasketaan metadataa (tavalliset viestit ja vastaukset; ei viestin sisältöä). Sisältöpohjaista spam-suodatusta tai komentoja ei voida sillä toteuttaa.
- Activity & XP → Discord → Enable tracking. Gateway connected ja botin jäsenyys palvelimessa tarkistetaan. Member linkittää henkilökohtaisen Discord-tilinsä OAuthilla.

## Twitch

- Connections → Twitch → Reconnect. Hyväksy uudet `user:read:chat`, `user:bot`, `channel:bot` -oikeudet. Uusi sovellus tai muuttuja ei ole tarpeen.
- Activity & XP → Twitch → Enable tracking. EventSub webhook -tilaus ja salaisuus luodaan automaattisesti käyttämällä App Access Tokenia. OAuth Redirect URL pysyy https://talk2me-saas-beta-production.up.railway.app/oauth/twitch/callback.
- Member linkittää oman Twitch-tilinsä erillisellä OAuthilla. Seurataan linkitetyn broadcasterin oman chatin viestejä; jaetun chatin muualta tulevat viestit jätetään pois.
- Twitchin oikeuksien myöntäminen, callback challenge ja viestien toimitus pitää vielä todentaa oikealla tilillä.

## XP-säännöt

1 XP / hyväksytty viesti / alusta; 100 XP päivässä / alusta; vähintään 5 s palkittujen viestien välillä. Creator voi säätää 0–100 XP, 0–10000 päiväkatto, 3–120 sekuntia. Katto on XP-katto, ei viestimäärä. Neljällä alustalla oletuskatto 400 XP päivässä. Nollasääntö pysäyttää palkitsemisen. Päivät ja kuukaudet UTC. Kuukausien XP lasketaan erikseen (ei tuhoavaa resettiä). Tasapisteissä liittymisaika, sitten sisäinen tunniste. Ranking sisältää vain nykyiset jäsenet, joilla on pisteitä; kuukauden palkintotekstit tulevat Creatorin Ranking rewards -osiosta. Ranking ei ole lukittu voittajahistoria eikä maksa palkintoja automaattisesti.

- Pisteet vain varmennetulle tilille, joka on kyseisen yhteisön jäsen. Alustatili voi olla liitetty vain yhteen TALK2ME-tiliin. Unlink lopettaa seuraamisen kaikissa yhteisöissä ja jättää jo ansaitut XP:t; tunniste jää varatuksi samalle tilille väärinkäytösten ehkäisemiseksi. Siirtoa toiseen TALK2ME-tiliin ei ole toteutettu.
- Ei julkista XP:n myöntämisendpointia. Dedup viestitunnisteella, lyhyt hyväksymisikkuna ja päiväraja; ei kattavaa botin/spamin tunnistusta. Discord metadataa, Telegram/Twitch/Kick yksinkertainen tekstin/komentojen rajaus; kaikki alustat eivät ilmoita bottitietoa.
- Pause pysäyttää pisteytyksen paikallisesti; ulkoista webhookia tai tilausta ei automaattisesti poisteta. Disconnect/reconnect pysäyttää pisteytyksen, ja seuranta aktivoidaan erikseen. Jos lopetat integraation pysyvästi, poista vain kyseisen SaaS-botin oma webhook tai SaaS-appin tilaus palveluntarjoajalta. Älä koske tuotannon tilauksiin.
- Viestitekstiä ei tallenneta tietokantaan. XP-kirjanpito säilyttää alustakohtaiset päiväsumat; viestitunnisteiden dedup-taulua siivotaan noin 2 päivän säilytysajalla käynnistyksessä ja tapahtumakäsittelyssä. Ilmoita jäsenille seurannan toiminnasta ja tarkista alustaehtojen sekä tietosuojan vaatimukset ennen avointa kaupallista julkaisua. Arvokkaat palkinnot edellyttävät erillistä petostenhallintaa ja kelpoisuus-/sääntöjen tarkistusta.
- Yksi Railway-replica ja SQLite-volume kuten V2.1.2:ssa. Ei vielä hajautettua jonoa, kattavaa häiriöpalautusta, kuormitustestausta tai tietoturva-auditointia.
- Memberin ranking päivittyy noin 12 sekunnin välein sivun ollessa näkyvissä; Creatorin Refresh-painike päivittää tilastot. Analytics näyttää palkittujen viestien lukumäärän, ei kaikkia chat-viestejä.

## Testaus

Aja `python -m unittest -v test_foundation test_studio test_activity` ja `node --check ui.js`, `node test_telegram_ui.js`. Testit käyttävät väliaikaisia tietokantoja ja simuloituja ulkoisia API-vastauksia. `browser_smoke_optional.py` voidaan ajaa erikseen Playwright+Chromium-ympäristössä; tämän paketin testiympäristössä paikallinen HTTP-navigointi estettiin ERR_BLOCKED_BY_ADMINISTRATOR. Oikeat webhookit, OAuthit, Discord Gateway ja Railway-deployment on vielä testattava. Älä lisää oikeita tunnuksia testitiedostoihin.

Virheen sattuessa: lähetä kuvakaappaus Activity & XP -tilasta tai Railway deploy-lokista. Piilota tokenit, webhook-salaisuudet, kutsukoodit, OAuth-code/state ja salausavain.

Viralliset dokumentit: https://github.com/KickEngineering/KickDevDocs/tree/main/events ; https://dev.twitch.tv/docs/eventsub/reference/chat/ ; https://dev.twitch.tv/docs/eventsub/handling-webhook-events/ ; https://core.telegram.org/bots/api ; https://discord.com/developers/docs/events/gateway
