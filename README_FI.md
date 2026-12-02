# TALK2ME V2.1.1 – Website, Onboarding & Creator Studio

## Päivitä vain uusi talk2me-saas-beta, ei Mybetin V1.9.8-palvelua

1. Railway: valitse nykyinen **talk2me-saas-beta**-palvelu ja ota sen Volumesta manuaalinen varmuuskopio (Backups). Varmista että se valmistui. Tallenna nykyinen GitHub-commit. Älä poista tai vaihda Volumea. Mybetin erillinen tuotantotietokanta tarvitsee oman varmuuskopionsa.
2. Pura ZIP. Lataa **PAIVITYS-kansion sisältö**, ei kansiota, GitHub-repositoryn `NLEJIMI/talk2me-saas-beta` juureen ja hyväksy vanhojen tiedostojen korvaaminen. Commit esim. `TALK2ME V2.1.1 Creator Studio`. Paketti olettaa V2.0.0:n `platform_db.py`, `railway.json`, `.gitignore` ja `test_foundation.py` säilyvän ennallaan.
3. Railway: nykyinen palvelu ja Volume `/beta-data`, yksi replica. `PORT=8000`, Networking Target Port 8000, `PUBLIC_ORIGIN=https://talk2me-saas-beta-production.up.railway.app` (käytä oikeaa domainia), nykyinen `BETA_SIGNUP_CODE` säilyvät. Älä lisää LOCAL_DEV:tä.
4. Deployment rakentaa Dockerfilen, asentaa cryptography- ja Pillow-kirjastot ja tekee uudet `studio_*`-taulut olemassa olevaan `/beta-data/talk2me-beta.sqlite3`-tiedostoon. V2.0-tauluja ei poisteta eikä niitä kirjoiteta uudelleen migraatiossa. Ei uutta palvelua, PostgreSQL:ää tai Volumea. Jos deploy epäonnistuu, tarkista Build Logs ja Deploy Logs; älä nollaa tietokantaa.
5. Avaa `/health` ja varmista `{"ok":true,"build":"2.1.1-studio"}`. Kirjaudu nykyisellä Creator- ja Member-tunnuksella; Floto, toinen yhteisö, jäsenyydet ja vanha kuvaus/väri pitäisi säilyä. Testaa brändäys, palkinnot, jäsenet ja Live Studio. Päivitä selaimen näkymä tarvittaessa Ctrl+F5.
6. Integraatiot ovat valinnaisia: sovellus käynnistyy ilman uusia ympäristömuuttujia. Lisää niitä vasta kun perusversio toimii.

## V2.1.1 – Twitch-päivitys

Päivitä vain V2.1.0 SaaS-repository. Tämä on rajattu päivitys; aiemmat Dockerfile, requirements.txt, platform_db.py, overlay-tiedostot ja Railway-asetukset jäävät ennalleen. PAIVITYS-kansiossa on vain muuttuneet tiedostot. Uusia tietokantatauluja ei tarvita. Säilytä STUDIO_ENCRYPTION_KEY ja kaikki vanhat ympäristömuuttujat.

## Creator Studio
- Overview: oikeat yhteisökohtaiset jäsen-, yhteys-, palkintorivi- ja arvontamäärät; onboarding-ohjeet. Ei keksittyä XP-tilastoa.
- Brand & settings: nimi, kuvaus, tagline, väri, logo (läpinäkyvyys säilyy) ja banneri. Kuvat PNG/JPEG/WebP, enintään 1 MiB ja 12 MP, palvelin skaalaa ja uudelleenkoodaa ne. Kuvat vain kirjautuneille yhteisön jäsenille.
- Connections: yhteisökohtaiset Kick OAuth, Discord OAuth + serverin valinta (owner/admin/manage server) sekä Telegram Bot API -varmistus ja Twitch-kanavan OAuth-tunnistus. Yksi ulkoinen kanava/palvelin/ryhmä voidaan linkittää yhteen yhteisöön kerrallaan.
- Ranking rewards: kuukauden palkintotaulukko, sijoitukset 1–100, vapaamuotoiset palkinnot. Member näkee valitun kuukauden palkinnot. Ei XP-laskentaa, rankingin tuloksia eikä automaattista palkinnon maksua tässä päivityksessä.
- Live Studio & OBS: manuaalinen osallistujalista (enintään 200), kirjainkoosta riippumattomat duplikaatit poistetaan, arvonta palvelimella `secrets.choice`, historia viimeisistä 20 arvonnasta, show/hide/reset. Arvonta säilyttää osallistujat; sama henkilö voi voittaa uudelleen. Save setup piilottaa overlayn ja tyhjentää edellisen voittajan, mutta säilyttää historian. Yksi pysyvä linkki per yhteisö. Rotate URL mitätöi vanhan osoitteen. Overlay näyttää vain julkaisun, ei osallistujalistaa tai yksityisiä asetuksia. Käytä osallistujien julkisia nimimerkkejä; älä syötä yksityisiä tietoja. OBS Browser Source: kopioi linkki, width 1920 height 1080; tausta on läpinäkyvä kortin ulkopuolella. Kun Hide, koko lähde on läpinäkyvä. Pidä linkki yksityisenä, koska se on lukuoikeuden antava avain. Arvontahistoria säilyy tietokannassa. Kyseessä on uusi yksinkertainen manuaaliarvonta, ei Mybetin vanhan Live Draw -moottorin siirto.
- Members: kertakäyttöinen 24 h kutsu, kopiointi, jäsenlista, jäsenen poisto. Yhteisövaihdin toimii myös Memberille. Creator voi olla toisessa yhteisössä Member. Uusi rekisteröityminen edelleen yksityisellä beta-koodilla.

## Valtuutusten käyttöönotto (alustan omistaja, kerran)

### 1. Salausavain
Luo omalla koneella PowerShellissä tai terminaalissa:
```
python -c "import secrets,base64; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```
Kopioi tulos Railway Variables -muuttujaan `STUDIO_ENCRYPTION_KEY`. Säilytä avain turvallisesti, älä lähetä chattiin tai GitHubiin. Avain on 32 satunnaisen tavun URL-safe base64, sisältää tavallisesti loppumerkin `=`. Älä vaihda avainta ilman avainmigraatiota: tallennetut tokenit vaativat alkuperäisen avaimen. Ilman avainta integraatioiden Connect-napit eivät ole käytössä. Vanhojen yhteyksien status tarkoittaa tallennettua valtuutusta, ei jatkuvaa tokenin tai botin toimivuuden tarkistusta.

### 2. Kick
Luo TALK2ME-betalle oma Developer App: https://docs.kick.com/getting-started/kick-apps-setup
- Redirect URL: `https://talk2me-saas-beta-production.up.railway.app/oauth/kick/callback` (täsmällinen, vaihda domain tarvittaessa).
- Scopes: `user:read`, `channel:read`. Ei chat:write eikä events:subscribe tässä vaiheessa.
- Railway: `KICK_CLIENT_ID`, `KICK_CLIENT_SECRET` uuden sovelluksen arvoilla. Älä kopioi Mybetin tuotantotunnuksia.
- Deploy, Creator Studio → Connections → Kick → Connect. Hyväksy Kickin OAuth. Sovellus tarkistaa valtuutetun kanavan API:sta ja tallentaa sen yhteisölle salattuna. OAuth 2.1 PKCE, kertakäyttöinen state, sidonta kirjautuneeseen istuntoon ja yhteisön owneriin.
- Ohjeet: https://docs.kick.com/getting-started/generating-tokens-oauth2-flow ja https://docs.kick.com/apis/channels

### 3. Discord
- Luo uusi TALK2ME Developer Application osoitteessa https://discord.com/developers/applications . OAuth2 → Redirects: `https://talk2me-saas-beta-production.up.railway.app/oauth/discord/callback`.
- Railway: `DISCORD_CLIENT_ID` ja `DISCORD_CLIENT_SECRET`. Deploy.
- Connections → Discord → Connect. Hyväksy `identify guilds`. Valitse palvelin, jossa sinulla on Owner/Administrator/Manage Server -oikeus. Oikeus tarkistetaan API:sta valinnan yhteydessä.
- Jos luot Discord-sovellukseen botin ja sallit palvelinasennukset, Studio näyttää erillisen Install bot -linkin valittuun palvelimeen, ilman laajoja botin oikeuksia. Linkitys ei vielä todenna botin asennusta tai vastaanota sen viestejä. Message Content Intent ja kanavakohtaiset oikeudet tarvitaan myöhemmin vasta viestimoottoria varten.
- https://discord.com/developers/docs/topics/oauth2 ja https://discord.com/developers/docs/resources/user#get-current-user-guilds

### 4. Telegram
- `STUDIO_ENCRYPTION_KEY` riittää Telegramin käyttöönottoon alustan puolella. Creator luo oman botin BotFatherilla (oma bot token per yhteisö) ja lisää botin oman ryhmän ylläpitäjäksi; älä käytä Mybetin nykyistä bottia. Anna vain tarvittavat oikeudet.
- Connections → Telegram → Connect, syötä token ja ryhmän ID (esim. negatiivinen -100...-tunniste tai julkisen ryhmän @username). Sovellus tarkistaa getMe/getChat/getChatMember API-kutsuilla, että botti on todellinen ja ryhmän ylläpitäjä. Botti- ja ryhmätunnus eivät saa olla käytössä toisessa yhteisössä. Token säilytetään salattuna eikä sitä palauteta käyttöliittymään. Tämä on botin hallintaan perustuva valtuutus, ei Telegram-käyttäjän henkilökohtainen OAuth-tunnistus.
- https://core.telegram.org/bots/api ja https://core.telegram.org/bots
- Disconnect poistaa yhteyden paikallisesti, ei peruuta valtuutusta ulkoisessa palvelussa tai poista botteja ryhmistä. Revokoi tarvittaessa Kickin/Discordin tiliasetuksissa tai BotFatherissa; älä käytä samaa tokenia muualla.

### 5. Twitch
- https://dev.twitch.tv/console/apps → Register Your Application. Nimi esim. TALK2ME, Category Website Integration tai Chat Bot, Client Type Confidential. Käytä omaa Twitch-sovellusta. Tilillä tarvitaan vahvistettu sähköposti ja 2FA.
- OAuth Redirect URL: `https://talk2me-saas-beta-production.up.railway.app/oauth/twitch/callback` (täsmällinen, muuta domain vain jos PUBLIC_ORIGIN muuttuu). Manage → Client ID, New Secret. Älä paljasta secretia.
- Railway: `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`. Vanha `STUDIO_ENCRYPTION_KEY` säilyy. Ilman Twitch-muuttujia Twitchin Connect on poissa käytöstä, muut toiminnot toimivat.
- Deploy, Creator Studio → Connections → Twitch → Connect. OAuth PKCE + kertakäyttöinen state, sidonta kirjautuneeseen istuntoon ja yhteisön Owner-rooliin. Twitchin token validoidaan ja Helix Get Users tarkistaa kirjautuneen kanavan; Client-Id-header on pakollinen. Yksi Twitch-kanava voi kuulua vain yhteen yhteisöön kerrallaan.
- Tässä vaiheessa tallennetaan Twitch-kanavan ID, login ja salattu tieto varmennuksesta, EI access- tai refresh-tokenia. Kyseessä on kanavan tunnistushetken varmistus, ei pysyvä OAuth-istunto eikä aktiivisen yhteyden jatkuva tarkistus. Chat-oikeuksia ei pyydetä. Kun chat/XP lisätään, Creator valtuuttaa tarvittavat oikeudet uudelleen; tokenin validointi, refresh ja EventSub toteutetaan silloin. Ei webhookia nyt.
- Disconnect poistaa paikallisen kanavalinkityksen. Twitchin ulkoinen sovellusvaltuutus voidaan poistaa tilin Connections-asetuksissa.
- https://dev.twitch.tv/docs/authentication/register-app/ ; https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/ ; https://dev.twitch.tv/docs/api/reference/users ; https://dev.twitch.tv/docs/authentication/validate-tokens/

## Testaus ja rajaukset
`python -m pip install -r requirements.txt` (Python 3.11+); `python -m unittest -v test_foundation test_studio`; `node --check ui.js`; `node --check overlay.js`.
Yhdeksän testikokonaisuutta läpäisty paikallisesti. Testit avaavat HTTP-palvelimen, käyttävät V2.0-tietokannan oikeaa skeemaa ennen migraatiota ja testaavat eristämisen, salatut tokenit, OAuth state/istunto/replay, Discord-palvelinoikeudet, kuvat, palkinnot, OBS-linkit ja tietojen säilymisen. Ulkoiset palvelupyynnöt simuloidaan. V2.1.0:n aiempi Chromium-testi estyi ympäristön rajoituksen vuoksi. V2.1.1:n selaintestiä ei suoritettu. Railwayn Docker-buildia tai live-API-tunnuksia ei ole testattu tässä ympäristössä. Ei täyttä tietoturva-auditointia.

Päivitetty Website on toimiva responsiivinen kirjautumis- ja markkinointisivu; esikatselukortti merkitty havainnekuvaksi. Member-näkymä on tässä versiossa kevyt jäsenprofiili ja palkinnot, ei vanhan PWA:n täydellinen siirto. Ei laskutusta, sähköpostivahvistusta, salasanan palautusta, automaattista token-refreshiä, chat-webhookeja, XP-moottoria, vanhoja giveaway-animaatioita, Blackjackia tai Horse Racea. Näitä ei saa väittää olevan käytössä. Valtuutus on pohja seuraavalle integraatiovaiheelle. Pidä kutsutesti yksityisenä, rajoita betakoodi ja arvioi käyttöoikeudet ja tietoturva ennen julkista avaamista. Vanhat OAuth-valtuudet eivät siirry Mybetistä automaattisesti.
